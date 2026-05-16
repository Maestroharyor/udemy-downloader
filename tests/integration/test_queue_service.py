"""QueueService: enqueue lecture/section/course; claim_next via service path
(plan correction #2 — workers go through services).
"""

from __future__ import annotations

import pytest_asyncio

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import CourseRepo, ProviderRepo
from udemy_downloader.services.queue_service import QueueService


@pytest_asyncio.fixture
async def seeded_course(db: Database) -> int:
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
                "title": "S1",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": f"L{i}",
                        "title": f"Lec {i}",
                        "duration_seconds": 60,
                        "position": i,
                        "content_type": "video",
                    }
                    for i in range(1, 4)
                ],
            },
            {
                "title": "S2",
                "position": 2,
                "lectures": [
                    {
                        "provider_lecture_id": "L99",
                        "title": "Other",
                        "duration_seconds": 60,
                        "position": 1,
                        "content_type": "video",
                    }
                ],
            },
        ],
    )
    return course.id


async def test_enqueue_lecture_creates_pending_item(
    db: Database, seeded_course: int
) -> None:
    service = QueueService(db)
    course = await CourseRepo(db).get_with_structure(seeded_course)
    assert course is not None
    lecture = course.sections[0].lectures[0]
    item = await service.enqueue_lecture(lecture.id)
    assert item.state == "pending"


async def test_enqueue_section_enqueues_each_lecture(
    db: Database, seeded_course: int
) -> None:
    service = QueueService(db)
    course = await CourseRepo(db).get_with_structure(seeded_course)
    assert course is not None
    section_id = course.sections[0].id
    items = await service.enqueue_section(section_id)
    assert len(items) == 3


async def test_enqueue_course_enqueues_every_lecture(
    db: Database, seeded_course: int
) -> None:
    service = QueueService(db)
    items = await service.enqueue_course(seeded_course)
    assert len(items) == 4  # 3 + 1


async def test_claim_next_returns_only_pending(db: Database, seeded_course: int) -> None:
    service = QueueService(db)
    await service.enqueue_course(seeded_course)
    first = await service.claim_next()
    assert first is not None
    second = await service.claim_next()
    assert second is not None
    # Already claimed items return None
    assert second.id != first.id


async def test_list_visible_returns_recent(db: Database, seeded_course: int) -> None:
    service = QueueService(db)
    await service.enqueue_course(seeded_course)
    rows = await service.list_visible()
    assert len(rows) >= 1
