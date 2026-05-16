"""Server-sent events bridge — `/queue/events` (plan M2.7).

Subscribes to download.{progress,started,completed,failed} on the in-process
event bus and emits a stream the queue page can consume via EventSource.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from udemy_downloader.events.topics import (
    DOWNLOAD_COMPLETED,
    DOWNLOAD_FAILED,
    DOWNLOAD_PROGRESS,
    DOWNLOAD_STARTED,
)

router = APIRouter()

_TOPICS = (
    DOWNLOAD_STARTED,
    DOWNLOAD_PROGRESS,
    DOWNLOAD_COMPLETED,
    DOWNLOAD_FAILED,
)


def _to_jsonable(payload: Any) -> Any:
    if dataclasses.is_dataclass(payload) and not isinstance(payload, type):
        return dataclasses.asdict(payload)
    return payload


@router.get("/queue/events")
async def queue_events(request: Request) -> EventSourceResponse:
    bus = request.app.state.pipeline_ctx.event_bus
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=200)

    async def _make_handler(topic: str):  # type: ignore[no-untyped-def]
        async def _handler(payload: Any) -> None:
            # Drop on full — 200-deep buffer; UI is best-effort.
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait((topic, _to_jsonable(payload)))

        return _handler

    handlers = {topic: await _make_handler(topic) for topic in _TOPICS}
    for topic, handler in handlers.items():
        bus.subscribe(topic, handler)

    async def _stream() -> AsyncIterator[dict[str, str]]:
        try:
            while True:
                if await request.is_disconnected():
                    return
                try:
                    topic, payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                yield {"event": topic, "data": json.dumps(payload, default=str)}
        finally:
            for topic, handler in handlers.items():
                bus.unsubscribe(topic, handler)

    return EventSourceResponse(_stream())
