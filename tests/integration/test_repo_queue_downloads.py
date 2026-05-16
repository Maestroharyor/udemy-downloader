"""QueueRepo: enqueue, claim_next_pending atomicity, state transitions.
DownloadRepo: attempt_number increments, mark_completed/failed terminal,
list_active filters by state.
"""

from __future__ import annotations

import pytest_asyncio

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import (
    CourseRepo,
    DownloadRepo,
    ProviderRepo,
    QueueRepo,
)


@pytest_asyncio.fixture
async def lecture_id(db: Database) -> int:
    pid = (await ProviderRepo(db).upsert(
        name="udemy", base_url="https://www.udemy.com", adapter_version="1.0.0", capabilities={}
    )).id
    course = await CourseRepo(db).upsert_summary(
        provider_id=pid,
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
    course_with_structure = await CourseRepo(db).get_with_structure(course.id)
    assert course_with_structure is not None
    return course_with_structure.sections[0].lectures[0].id


async def test_enqueue_creates_pending_item(db: Database, lecture_id: int) -> None:
    repo = QueueRepo(db)
    item = await repo.enqueue(lecture_id=lecture_id)
    assert item.id is not None
    assert item.state == "pending"
    assert item.priority == 3


async def test_claim_next_pending_returns_none_when_empty(db: Database) -> None:
    repo = QueueRepo(db)
    assert await repo.claim_next_pending() is None


async def test_claim_next_pending_flips_state(db: Database, lecture_id: int) -> None:
    repo = QueueRepo(db)
    item = await repo.enqueue(lecture_id=lecture_id)
    claimed = await repo.claim_next_pending()
    assert claimed is not None
    assert claimed.id == item.id
    assert claimed.state == "in_progress"
    # Subsequent claim returns nothing — already in_progress.
    assert await repo.claim_next_pending() is None


async def test_claim_respects_priority_and_age(db: Database, lecture_id: int) -> None:
    repo = QueueRepo(db)
    a = await repo.enqueue(lecture_id=lecture_id, priority=3)
    b = await repo.enqueue(lecture_id=lecture_id, priority=1)
    c = await repo.enqueue(lecture_id=lecture_id, priority=3)

    # Highest priority (lowest number) wins, ties broken by created_at
    first = await repo.claim_next_pending()
    assert first is not None and first.id == b.id

    second = await repo.claim_next_pending()
    assert second is not None and second.id == a.id

    third = await repo.claim_next_pending()
    assert third is not None and third.id == c.id


async def test_set_state_writes_error_message(db: Database, lecture_id: int) -> None:
    repo = QueueRepo(db)
    item = await repo.enqueue(lecture_id=lecture_id)
    await repo.set_state(item.id, "failed", error_message="timeout")
    after = await repo.get(item.id)
    assert after is not None
    assert after.state == "failed"
    assert after.error_message == "timeout"


async def test_download_attempt_number_increments(db: Database, lecture_id: int) -> None:
    queue_repo = QueueRepo(db)
    download_repo = DownloadRepo(db)
    item = await queue_repo.enqueue(lecture_id=lecture_id)

    a = await download_repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )
    b = await download_repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )
    assert a.attempt_number == 1
    assert b.attempt_number == 2


async def test_download_mark_completed_terminal(db: Database, lecture_id: int) -> None:
    item = await QueueRepo(db).enqueue(lecture_id=lecture_id)
    repo = DownloadRepo(db)
    download = await repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )
    await repo.mark_completed(download.id, file_path="/tmp/out.mp4")
    after = await repo.get(download.id)
    assert after is not None
    assert after.state == "completed"
    assert after.file_path == "/tmp/out.mp4"
    assert after.ended_at is not None


async def test_download_mark_failed_records_error(db: Database, lecture_id: int) -> None:
    item = await QueueRepo(db).enqueue(lecture_id=lecture_id)
    repo = DownloadRepo(db)
    download = await repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )
    await repo.mark_failed(
        download.id,
        error_code="aes128_unsupported",
        error_message="not supported",
        terminal_state="stream_only",
    )
    after = await repo.get(download.id)
    assert after is not None
    assert after.state == "stream_only"
    assert after.error_code == "aes128_unsupported"


async def test_download_set_progress_and_variant(db: Database, lecture_id: int) -> None:
    item = await QueueRepo(db).enqueue(lecture_id=lecture_id)
    repo = DownloadRepo(db)
    d = await repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )
    await repo.set_progress(d.id, segments_total=100, segments_completed=10, bytes_downloaded=4096)
    await repo.set_variant(d.id, quality="1080p", encryption_type="clear")
    after = await repo.get(d.id)
    assert after is not None
    assert after.segments_total == 100
    assert after.segments_completed == 10
    assert after.bytes_downloaded == 4096
    assert after.variant_quality == "1080p"
    assert after.encryption_type == "clear"


async def test_list_active_filters_terminal_states(db: Database, lecture_id: int) -> None:
    item = await QueueRepo(db).enqueue(lecture_id=lecture_id)
    repo = DownloadRepo(db)
    a = await repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )  # default state: analyzing → active
    b = await repo.create_attempt(
        queue_item_id=item.id,
        lecture_id=lecture_id,
        adapter_version="1.0.0",
        endpoint_registry_version=None,
    )
    await repo.mark_completed(b.id, file_path="/tmp/x.mp4")

    active = await repo.list_active()
    ids = [d.id for d in active]
    assert a.id in ids
    assert b.id not in ids
