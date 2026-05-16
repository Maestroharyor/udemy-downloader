"""In-process async pub/sub event bus.

Spec §7. Not a queue, not a broker, not persistent. Subscribers are async
callables; one slow/broken subscriber never affects another publisher or
peer subscriber. `download.progress` is rate-limited per-download at 500 ms
(§7.4) so a chatty pipeline can't event-storm the UI.

The bus depends only on stdlib + DTOs (enforced by import-linter contract).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from udemy_downloader.events.topics import DOWNLOAD_PROGRESS

log = logging.getLogger(__name__)

Subscriber = Callable[[Any], Awaitable[None]]

PROGRESS_RATE_LIMIT_SECONDS = 0.5


class EventBus:
    """Single-process async pub/sub.

    Publishers fire-and-forget. Each subscriber runs in its own task;
    exceptions are logged and swallowed so they do not propagate.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Subscriber]] = defaultdict(list)
        # Per-download timestamp of last progress event published.
        self._last_progress_at: dict[int, float] = {}
        # Track tasks so we can await drain on shutdown.
        self._tasks: set[asyncio.Task[None]] = set()

    def subscribe(self, topic: str, handler: Subscriber) -> None:
        self._subscribers[topic].append(handler)

    def unsubscribe(self, topic: str, handler: Subscriber) -> None:
        if handler in self._subscribers[topic]:
            self._subscribers[topic].remove(handler)

    def publish(self, topic: str, payload: Any) -> None:
        """Publish without awaiting; subscribers run as background tasks.

        Rate-limited for `download.progress`: drop events that arrive within
        500 ms of the previous event for the same download_id.
        """
        if topic == DOWNLOAD_PROGRESS and not self._allow_progress(payload):
            return
        for handler in tuple(self._subscribers.get(topic, ())):
            task = asyncio.create_task(self._safe_invoke(handler, payload, topic))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def publish_and_wait(self, topic: str, payload: Any) -> None:
        """Variant for tests — runs subscribers serially in the current task and
        waits for them. Still isolates exceptions.
        """
        if topic == DOWNLOAD_PROGRESS and not self._allow_progress(payload):
            return
        for handler in tuple(self._subscribers.get(topic, ())):
            await self._safe_invoke(handler, payload, topic)

    async def drain(self) -> None:
        """Wait for all in-flight subscriber tasks to finish (used in tests/shutdown)."""
        if not self._tasks:
            return
        await asyncio.gather(*tuple(self._tasks), return_exceptions=True)

    @staticmethod
    async def _safe_invoke(handler: Subscriber, payload: Any, topic: str) -> None:
        try:
            await handler(payload)
        except Exception:
            log.exception("subscriber for %s raised", topic)

    def _allow_progress(self, payload: Any) -> bool:
        download_id = getattr(payload, "download_id", None)
        if download_id is None:
            return True
        now = time.monotonic()
        last = self._last_progress_at.get(download_id)
        if last is not None and (now - last) < PROGRESS_RATE_LIMIT_SECONDS:
            return False
        self._last_progress_at[download_id] = now
        return True


_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    """Process-wide singleton; reset by tests via `reset_event_bus()`."""
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus


def reset_event_bus() -> None:
    global _bus
    _bus = None
