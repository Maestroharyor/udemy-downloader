"""Crash-resume: orphan downloads (non-terminal state) on startup are resumed
via the service layer (plan correction #2 / spec §5).
"""

from __future__ import annotations

import pytest_asyncio

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import (
    CourseRepo,
    ProviderRepo,
    QueueRepo,
)
from udemy_downloader.services.download_service import DownloadService


@pytest_asyncio.fixture
async def lecture_id(db: Database) -> int:
    p = await ProviderRepo(db).upsert(
        name="udemy", base_url="https://www.udemy.com", adapter_version="1.0.0", capabilities={}
    )
    course = await CourseRepo(db).upsert_summary(
        provider_id=p.id,
        provider_course_id="100",
        title="C",
        slug="c",
        instructor=None,
        thumbnail_url=None,
        duration_seconds=None,
        lecture_count=None,
        completion_percentage=None,
        last_activity_at=None,
        enrollment_kind="purchased",
        adapter_version="1.0.0",
    )
    await CourseRepo(db).replace_structure(
        course.id,
        sections=[
            {
                "title": "S",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": "L1",
                        "title": "X",
                        "duration_seconds": 60,
                        "position": 1,
                        "content_type": "video",
                    }
                ],
            }
        ],
    )
    course_full = await CourseRepo(db).get_with_structure(course.id)
    assert course_full is not None
    return course_full.sections[0].lectures[0].id


async def test_list_orphans_returns_only_non_terminal(
    db: Database, lecture_id: int
) -> None:
    """list_orphans excludes downloads in terminal states; lifespan uses this
    to drive crash-resume.
    """
    service = DownloadService(db, adapter_version="1.0.0")
    qi = await QueueRepo(db).enqueue(lecture_id=lecture_id)
    a = await service.start_attempt(qi.id, lecture_id=lecture_id)  # analyzing
    b = await service.start_attempt(qi.id, lecture_id=lecture_id)
    await service.mark_completed(b.id, file_path="/x.mp4")
    c = await service.start_attempt(qi.id, lecture_id=lecture_id)
    await service.mark_failed(c.id, error_code="x", error_message="y")

    orphans = await service.list_orphans()
    orphan_ids = {d.id for d in orphans}
    assert a.id in orphan_ids
    assert b.id not in orphan_ids
    assert c.id not in orphan_ids
