"""Download ledger repository (spec §15.3) — append-only attempt history."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Download


class DownloadRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def create_attempt(
        self,
        *,
        queue_item_id: int,
        lecture_id: int,
        adapter_version: str,
        endpoint_registry_version: str | None,
        temp_dir_path: str | None = None,
    ) -> Download:
        async with self._db.write_scope() as session:
            count = await session.scalar(
                select(func.count(Download.id)).where(Download.queue_item_id == queue_item_id)
            )
            attempt = (count or 0) + 1
            download = Download(
                queue_item_id=queue_item_id,
                lecture_id=lecture_id,
                attempt_number=attempt,
                state="analyzing",
                adapter_version=adapter_version,
                endpoint_registry_version=endpoint_registry_version,
                temp_dir_path=temp_dir_path,
            )
            session.add(download)
            await session.flush()
            return download

    async def get(self, download_id: int) -> Download | None:
        async with self._db.session_scope() as session:
            return await session.get(Download, download_id)

    async def set_state(self, download_id: int, state: str) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Download, download_id)
            if row is None:
                return
            row.state = state

    async def set_progress(
        self,
        download_id: int,
        *,
        segments_total: int | None = None,
        segments_completed: int | None = None,
        bytes_downloaded: int | None = None,
    ) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Download, download_id)
            if row is None:
                return
            if segments_total is not None:
                row.segments_total = segments_total
            if segments_completed is not None:
                row.segments_completed = segments_completed
            if bytes_downloaded is not None:
                row.bytes_downloaded = bytes_downloaded

    async def set_variant(
        self, download_id: int, *, quality: str | None, encryption_type: str | None
    ) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Download, download_id)
            if row is None:
                return
            row.variant_quality = quality
            row.encryption_type = encryption_type

    async def set_encryption_kid(self, download_id: int, kid_hex: str) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Download, download_id)
            if row is None:
                return
            row.encryption_kid = kid_hex

    async def mark_completed(self, download_id: int, *, file_path: str) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Download, download_id)
            if row is None:
                return
            row.state = "completed"
            row.file_path = file_path
            row.ended_at = datetime.now(UTC)

    async def mark_failed(
        self,
        download_id: int,
        *,
        error_code: str,
        error_message: str,
        terminal_state: str = "failed",
    ) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Download, download_id)
            if row is None:
                return
            row.state = terminal_state
            row.error_code = error_code
            row.error_message = error_message
            row.ended_at = datetime.now(UTC)

    async def list_active(self) -> list[Download]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Download).where(
                    Download.state.in_(
                        ("analyzing", "manifest", "segmenting", "merging", "finalizing")
                    )
                )
            )
            return list(result.scalars().all())

    async def list_for_queue_item(self, queue_item_id: int) -> list[Download]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Download)
                .where(Download.queue_item_id == queue_item_id)
                .order_by(Download.attempt_number)
            )
            return list(result.scalars().all())
