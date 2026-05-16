"""Download service — start an attempt, transition states, list orphans.

Workers call this; never DownloadRepo directly (plan correction #2). Crash-
resume (M2.8) uses `list_orphans()` from the lifespan; startup never queries
repositories directly either.
"""

from __future__ import annotations

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Download
from udemy_downloader.db.repositories import DownloadRepo
from udemy_downloader.state import DownloadSM, DownloadStates


class DownloadService:
    def __init__(self, db: Database, *, adapter_version: str) -> None:
        self._db = db
        self._repo = DownloadRepo(db)
        self._adapter_version = adapter_version

    async def start_attempt(
        self, queue_item_id: int, *, lecture_id: int | None = None
    ) -> Download:
        if lecture_id is None:
            from udemy_downloader.db.repositories import QueueRepo

            qi = await QueueRepo(self._db).get(queue_item_id)
            if qi is None:
                raise ValueError(f"queue item {queue_item_id} not found")
            lecture_id = qi.lecture_id
        return await self._repo.create_attempt(
            queue_item_id=queue_item_id,
            lecture_id=lecture_id,
            adapter_version=self._adapter_version,
            endpoint_registry_version=None,
        )

    async def get(self, download_id: int) -> Download | None:
        return await self._repo.get(download_id)

    async def transition(self, download_id: int, trigger: str) -> str:
        """Apply an SM trigger to the download row. Returns the new state."""
        download = await self._repo.get(download_id)
        if download is None:
            raise ValueError(f"download {download_id} not found")
        new_state = DownloadSM.transition(DownloadStates(download.state), trigger)
        await self._repo.set_state(download_id, new_state.value)
        return new_state.value

    async def set_progress(
        self,
        download_id: int,
        *,
        segments_total: int | None = None,
        segments_completed: int | None = None,
        bytes_downloaded: int | None = None,
    ) -> None:
        await self._repo.set_progress(
            download_id,
            segments_total=segments_total,
            segments_completed=segments_completed,
            bytes_downloaded=bytes_downloaded,
        )

    async def set_variant(
        self,
        download_id: int,
        *,
        quality: str | None = None,
        encryption_type: str | None = None,
    ) -> None:
        await self._repo.set_variant(
            download_id, quality=quality, encryption_type=encryption_type
        )

    async def mark_completed(self, download_id: int, *, file_path: str) -> None:
        await self._repo.mark_completed(download_id, file_path=file_path)

    async def mark_failed(
        self,
        download_id: int,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        await self._repo.mark_failed(
            download_id,
            error_code=error_code,
            error_message=error_message,
            terminal_state=DownloadStates.FAILED.value,
        )

    async def mark_stream_only(
        self,
        download_id: int,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        """Terminal failure for DRM/SAMPLE-AES/AES128_unsupported."""
        await self._repo.mark_failed(
            download_id,
            error_code=error_code,
            error_message=error_message,
            terminal_state=DownloadStates.STREAM_ONLY.value,
        )

    async def list_orphans(self) -> list[Download]:
        """Non-terminal downloads — used by crash-resume in M2.8."""
        return await self._repo.list_active()
