"""Worker pool — claim queue items via QueueService, run them through the
PipelineOrchestrator. Workers go through services, never repos directly
(plan correction #2, spec §5).

The pool re-resolves the active session before each item via the
`session_provider` callback. This prevents the stale-token bug: the lifespan
constructs the pipeline context at startup when no session may exist yet,
and the user pastes a token mid-run. The provider returns the *current*
encrypted+decrypted session each iteration.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from udemy_downloader.dtos import SessionDTO
from udemy_downloader.engine.pipeline import PipelineContext, PipelineOrchestrator
from udemy_downloader.services.queue_service import QueueService
from udemy_downloader.state import DownloadStates

log = logging.getLogger(__name__)


@dataclass
class WorkerPoolConfig:
    workers: int = 3
    poll_interval_seconds: float = 0.5


SessionProvider = Callable[[], Awaitable[SessionDTO | None]]


class WorkerPool:
    def __init__(
        self,
        ctx: PipelineContext,
        queue_service: QueueService,
        config: WorkerPoolConfig | None = None,
        *,
        session_provider: SessionProvider | None = None,
    ) -> None:
        self._ctx = ctx
        self._queue_service = queue_service
        self._config = config or WorkerPoolConfig()
        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []
        self._session_provider = session_provider

    async def _refresh_session(self) -> bool:
        """Pull the current active session and stamp it onto the pipeline ctx.
        Returns False if there is no usable session (caller should fail items
        with a clear reason rather than going to the network with no token).
        """
        if self._session_provider is None:
            return bool(self._ctx.session.access_token)
        fresh = await self._session_provider()
        if fresh is None or not fresh.access_token:
            return False
        self._ctx.session = fresh
        return True

    def start(self) -> None:
        for i in range(self._config.workers):
            task = asyncio.create_task(self._worker(worker_id=i))
            self._tasks.append(task)

    async def stop(self) -> None:
        self._stop_event.set()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self._stop_event.clear()

    async def drain_once(self) -> int:
        orchestrator = PipelineOrchestrator(self._ctx)
        processed = 0
        while True:
            item = await self._queue_service.claim_next()
            if item is None:
                return processed
            if not await self._refresh_session():
                await self._queue_service.mark_failed(
                    item.id,
                    reason="no active session — paste your access_token at /auth first",
                )
                processed += 1
                continue
            try:
                download = await self._ctx.download_service.start_attempt(
                    item.id, lecture_id=item.lecture_id
                )
                await orchestrator.run(download.id)
                final = await self._ctx.download_service.get(download.id)
                if final and final.state == DownloadStates.COMPLETED.value:
                    await self._queue_service.mark_completed(item.id)
                else:
                    reason = (
                        final.error_message if final else None
                    ) or "pipeline ended non-completed"
                    await self._queue_service.mark_failed(item.id, reason=reason)
            except Exception as exc:
                log.exception("worker error processing queue item %s", item.id)
                await self._queue_service.mark_failed(item.id, reason=str(exc))
            processed += 1

    async def _worker(self, worker_id: int) -> None:
        orchestrator = PipelineOrchestrator(self._ctx)
        while not self._stop_event.is_set():
            try:
                item = await self._queue_service.claim_next()
            except Exception:
                log.exception("worker %d claim failed", worker_id)
                await asyncio.sleep(self._config.poll_interval_seconds)
                continue
            if item is None:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=self._config.poll_interval_seconds,
                    )
                continue
            if not await self._refresh_session():
                await self._queue_service.mark_failed(
                    item.id,
                    reason="no active session — paste your access_token at /auth first",
                )
                continue
            try:
                download = await self._ctx.download_service.start_attempt(
                    item.id, lecture_id=item.lecture_id
                )
                await orchestrator.run(download.id)
                final = await self._ctx.download_service.get(download.id)
                if final and final.state == DownloadStates.COMPLETED.value:
                    await self._queue_service.mark_completed(item.id)
                else:
                    reason = (
                        final.error_message if final else None
                    ) or "pipeline failed"
                    await self._queue_service.mark_failed(item.id, reason=reason)
            except Exception as exc:
                log.exception("worker %d processing %s failed", worker_id, item.id)
                await self._queue_service.mark_failed(item.id, reason=str(exc))
