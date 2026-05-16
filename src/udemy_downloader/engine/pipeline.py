"""Pipeline orchestrator (spec §11.3).

Drives a Download row through the §12.3 SM until terminal. Crash-resume is
"load row, look at state, dispatch" — same code path as a fresh start.

The `adapter` field on PipelineContext is typed loose because the engine
layer must not import provider-specific modules directly (spec §5). The
pipeline only calls methods on the `ProviderAdapter` ABC.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from udemy_downloader.dtos import SessionDTO
from udemy_downloader.engine.stages.analysis import run_analysis
from udemy_downloader.engine.stages.decrypt import run_decrypt
from udemy_downloader.engine.stages.finalize import run_finalize
from udemy_downloader.engine.stages.manifest import run_manifest
from udemy_downloader.engine.stages.merge import run_merge
from udemy_downloader.engine.stages.segments import run_segments
from udemy_downloader.events.bus import EventBus
from udemy_downloader.services.course_service import CourseService
from udemy_downloader.services.download_service import DownloadService
from udemy_downloader.services.keystore_service import KeystoreService
from udemy_downloader.state import DownloadStates

log = logging.getLogger(__name__)


@dataclass
class PipelineContext:
    db: Any
    adapter: Any  # ProviderAdapter — typed loose to keep §5 layering
    session: SessionDTO
    download_service: DownloadService
    course_service: CourseService
    event_bus: EventBus
    storage_root: Path = Path("./storage")
    ffmpeg_path: str = ""
    mp4decrypt_path: str = ""        # M2.10.2; empty means "not on PATH"
    keystore: KeystoreService | None = None  # M2.10.4 injects; None outside DRM tests


class PipelineOrchestrator:
    def __init__(self, ctx: PipelineContext) -> None:
        self._ctx = ctx

    async def run(self, download_id: int) -> None:
        max_iterations = 12
        for _ in range(max_iterations):
            download = await self._ctx.download_service.get(download_id)
            if download is None:
                return
            current = DownloadStates(download.state)
            if current in (
                DownloadStates.COMPLETED,
                DownloadStates.FAILED,
                DownloadStates.STREAM_ONLY,
            ):
                return

            advanced = await self._dispatch(current, download_id)
            if not advanced:
                log.debug("pipeline halted at %s for download %s", current, download_id)
                return

    async def _dispatch(self, current: DownloadStates, download_id: int) -> bool:
        if current == DownloadStates.ANALYZING:
            await run_analysis(self._ctx, download_id)
            return True
        if current == DownloadStates.MANIFEST:
            await run_manifest(self._ctx, download_id)
            return True
        if current == DownloadStates.SEGMENTING:
            await run_segments(self._ctx, download_id)
            return True
        if current == DownloadStates.DECRYPTING:
            await run_decrypt(self._ctx, download_id)
            return True
        if current == DownloadStates.MERGING:
            await run_merge(self._ctx, download_id)
            return True
        if current == DownloadStates.FINALIZING:
            await run_finalize(self._ctx, download_id)
            return True
        return False
