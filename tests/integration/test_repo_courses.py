"""CourseRepo + LectureRepo: upsert idempotent, structure replacement atomic,
get_with_structure eager-loads sections+lectures.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest_asyncio

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import CourseRepo, LectureRepo, ProviderRepo


@pytest_asyncio.fixture
async def provider_id(db: Database) -> int:
    p = await ProviderRepo(db).upsert(
        name="udemy", base_url="https://www.udemy.com", adapter_version="1.0.0", capabilities={}
    )
    return p.id


async def _add_course(
    db: Database,
    provider_id: int,
    *,
    pcid: str = "100",
    title: str = "Test Course",
    last_activity_at: datetime | None = None,
    **extra: Any,
) -> int:
    repo = CourseRepo(db)
    defaults: dict[str, Any] = dict(
        provider_id=provider_id,
        provider_course_id=pcid,
        title=title,
        slug="test-course",
        instructor="Instructor",
        thumbnail_url=None,
        duration_seconds=3600,
        lecture_count=10,
        completion_percentage=0.0,
        last_activity_at=last_activity_at,
        enrollment_kind="purchased",
        adapter_version="1.0.0",
    )
    defaults.update(extra)
    course = await repo.upsert_summary(**defaults)
    return course.id


async def test_upsert_summary_creates_then_updates(db: Database, provider_id: int) -> None:
    cid = await _add_course(db, provider_id, title="Original")
    cid2 = await _add_course(db, provider_id, title="Updated")
    assert cid == cid2  # same row, updated in place
    course = await CourseRepo(db).get(cid)
    assert course is not None and course.title == "Updated"


async def test_list_all_orders_by_last_activity_desc(db: Database, provider_id: int) -> None:
    from datetime import datetime

    early = datetime(2025, 1, 1, tzinfo=UTC)
    late = datetime(2026, 4, 1, tzinfo=UTC)
    a = await _add_course(db, provider_id, pcid="A", title="A", last_activity_at=early)
    b = await _add_course(db, provider_id, pcid="B", title="B", last_activity_at=late)
    c = await _add_course(db, provider_id, pcid="C", title="C", last_activity_at=None)

    courses = await CourseRepo(db).list_all(provider_id)
    ids = [c.id for c in courses]
    # Most recent first; nulls last.
    assert ids[0] == b
    assert ids[-1] == c
    assert a in ids


async def test_replace_structure_atomically_swaps(db: Database, provider_id: int) -> None:
    cid = await _add_course(db, provider_id)
    repo = CourseRepo(db)

    await repo.replace_structure(
        cid,
        sections=[
            {
                "title": "Sec 1",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": "L1",
                        "title": "Intro",
                        "duration_seconds": 60,
                        "position": 1,
                        "content_type": "video",
                    },
                    {
                        "provider_lecture_id": "L2",
                        "title": "Setup",
                        "duration_seconds": 120,
                        "position": 2,
                        "content_type": "video",
                    },
                ],
            }
        ],
    )
    course = await repo.get_with_structure(cid)
    assert course is not None
    assert len(course.sections) == 1
    assert [lec.title for lec in course.sections[0].lectures] == ["Intro", "Setup"]

    # Replacing again wipes the old structure cleanly.
    await repo.replace_structure(
        cid,
        sections=[
            {
                "title": "Sec A",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": "L9",
                        "title": "New",
                        "duration_seconds": 30,
                        "position": 1,
                        "content_type": "video",
                    }
                ],
            },
            {"title": "Sec B", "position": 2, "lectures": []},
        ],
    )
    course = await repo.get_with_structure(cid)
    assert course is not None
    assert [s.title for s in course.sections] == ["Sec A", "Sec B"]
    assert [lec.title for lec in course.sections[0].lectures] == ["New"]


async def test_lecture_repo_update_drm(db: Database, provider_id: int) -> None:
    cid = await _add_course(db, provider_id)
    await CourseRepo(db).replace_structure(
        cid,
        sections=[
            {
                "title": "S",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": "L1",
                        "title": "X",
                        "duration_seconds": 1,
                        "position": 1,
                        "content_type": "video",
                    }
                ],
            }
        ],
    )
    course = await CourseRepo(db).get_with_structure(cid)
    assert course is not None
    lecture_id = course.sections[0].lectures[0].id

    repo = LectureRepo(db)
    await repo.update_drm(lecture_id, stream_type="hls", drm_status="widevine")
    lecture = await repo.get(lecture_id)
    assert lecture is not None
    assert lecture.drm_status == "widevine"
    assert lecture.stream_type == "hls"
