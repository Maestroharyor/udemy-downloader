"""Event bus: pub/sub, error isolation, progress rate-limiting."""

from __future__ import annotations

import asyncio

import pytest

from udemy_downloader.dtos.events import DownloadProgressEvent, DownloadStartedEvent
from udemy_downloader.events.bus import (
    PROGRESS_RATE_LIMIT_SECONDS,
    EventBus,
)
from udemy_downloader.events.topics import (
    DOWNLOAD_PROGRESS,
    DOWNLOAD_STARTED,
)


@pytest.mark.asyncio
async def test_subscribe_and_publish_and_wait() -> None:
    bus = EventBus()
    received: list[DownloadStartedEvent] = []

    async def handler(payload: DownloadStartedEvent) -> None:
        received.append(payload)

    bus.subscribe(DOWNLOAD_STARTED, handler)
    await bus.publish_and_wait(DOWNLOAD_STARTED, DownloadStartedEvent(download_id=1, lecture_id=10))

    assert len(received) == 1
    assert received[0].download_id == 1


@pytest.mark.asyncio
async def test_publish_fire_and_forget_drains() -> None:
    bus = EventBus()
    received: list[int] = []

    async def handler(payload: DownloadStartedEvent) -> None:
        received.append(payload.download_id)

    bus.subscribe(DOWNLOAD_STARTED, handler)
    bus.publish(DOWNLOAD_STARTED, DownloadStartedEvent(download_id=42, lecture_id=1))
    bus.publish(DOWNLOAD_STARTED, DownloadStartedEvent(download_id=43, lecture_id=2))
    await bus.drain()

    assert sorted(received) == [42, 43]


@pytest.mark.asyncio
async def test_subscriber_exception_isolated() -> None:
    bus = EventBus()
    good_received: list[int] = []

    async def bad(_: DownloadStartedEvent) -> None:
        raise RuntimeError("oops")

    async def good(payload: DownloadStartedEvent) -> None:
        good_received.append(payload.download_id)

    bus.subscribe(DOWNLOAD_STARTED, bad)
    bus.subscribe(DOWNLOAD_STARTED, good)
    # Should not raise even though bad subscriber throws
    await bus.publish_and_wait(DOWNLOAD_STARTED, DownloadStartedEvent(download_id=1, lecture_id=1))

    assert good_received == [1]


@pytest.mark.asyncio
async def test_progress_rate_limited_per_download() -> None:
    bus = EventBus()
    received: list[int] = []

    async def handler(payload: DownloadProgressEvent) -> None:
        received.append(payload.segments_completed)

    bus.subscribe(DOWNLOAD_PROGRESS, handler)

    # First event: allowed
    await bus.publish_and_wait(DOWNLOAD_PROGRESS, DownloadProgressEvent(1, 10, 100, 1000))
    # Immediate second event for same download_id: dropped
    await bus.publish_and_wait(DOWNLOAD_PROGRESS, DownloadProgressEvent(1, 11, 100, 1100))
    # Different download: allowed
    await bus.publish_and_wait(DOWNLOAD_PROGRESS, DownloadProgressEvent(2, 5, 50, 500))

    assert received == [10, 5]

    # After waiting past the rate limit, same download is allowed again
    await asyncio.sleep(PROGRESS_RATE_LIMIT_SECONDS + 0.05)
    await bus.publish_and_wait(DOWNLOAD_PROGRESS, DownloadProgressEvent(1, 20, 100, 2000))
    assert received == [10, 5, 20]


@pytest.mark.asyncio
async def test_unsubscribe_stops_delivery() -> None:
    bus = EventBus()
    received: list[int] = []

    async def handler(payload: DownloadStartedEvent) -> None:
        received.append(payload.download_id)

    bus.subscribe(DOWNLOAD_STARTED, handler)
    bus.unsubscribe(DOWNLOAD_STARTED, handler)
    await bus.publish_and_wait(DOWNLOAD_STARTED, DownloadStartedEvent(download_id=1, lecture_id=1))
    assert received == []
