"""DownloadService: start_attempt creates the row in `analyzing`, list_orphans
returns non-terminal rows, terminal mark methods write the right state.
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
async def queue_item_id(db: Database) -> int:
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
    item = await QueueRepo(db).enqueue(lecture_id=course_full.sections[0].lectures[0].id)
    return item.id


async def test_start_attempt_creates_analyzing_row(db: Database, queue_item_id: int) -> None:
    service = DownloadService(db, adapter_version="1.0.0")
    download = await service.start_attempt(queue_item_id)
    assert download.state == "analyzing"
    assert download.attempt_number == 1


async def test_subsequent_attempts_increment(db: Database, queue_item_id: int) -> None:
    service = DownloadService(db, adapter_version="1.0.0")
    a = await service.start_attempt(queue_item_id)
    await service.mark_failed(a.id, error_code="x", error_message="y")
    b = await service.start_attempt(queue_item_id)
    assert b.attempt_number == 2


async def test_mark_stream_only_terminal(db: Database, queue_item_id: int) -> None:
    service = DownloadService(db, adapter_version="1.0.0")
    download = await service.start_attempt(queue_item_id)
    await service.mark_stream_only(
        download.id, error_code="widevine", error_message="DRM"
    )
    after = await service.get(download.id)
    assert after is not None
    assert after.state == "stream_only"
    assert after.error_code == "widevine"


async def test_list_orphans_returns_non_terminal(
    db: Database, queue_item_id: int
) -> None:
    service = DownloadService(db, adapter_version="1.0.0")
    a = await service.start_attempt(queue_item_id)
    b = await service.start_attempt(queue_item_id)
    await service.mark_completed(b.id, file_path="/tmp/x.mp4")

    orphans = await service.list_orphans()
    assert a.id in [d.id for d in orphans]
    assert b.id not in [d.id for d in orphans]
