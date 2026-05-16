"""Queue-item repository.

State transitions go through the QueueSM in services; this layer just stores.
"""

from __future__ import annotations

from sqlalchemy import select

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import QueueItem


class QueueRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def enqueue(self, *, lecture_id: int, priority: int = 3) -> QueueItem:
        async with self._db.write_scope() as session:
            item = QueueItem(lecture_id=lecture_id, priority=priority)
            session.add(item)
            await session.flush()
            return item

    async def list_all(self, *, limit: int = 200) -> list[QueueItem]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(QueueItem)
                .order_by(QueueItem.priority, QueueItem.created_at)
                .limit(limit)
            )
            return list(result.scalars().all())

    async def list_by_state(self, state: str, *, limit: int = 200) -> list[QueueItem]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(QueueItem)
                .where(QueueItem.state == state)
                .order_by(QueueItem.priority, QueueItem.created_at)
                .limit(limit)
            )
            return list(result.scalars().all())

    async def claim_next_pending(self) -> QueueItem | None:
        """Atomically pick the next pending item and flip it to in_progress."""
        async with self._db.write_scope() as session:
            result = await session.execute(
                select(QueueItem)
                .where(QueueItem.state == "pending")
                .order_by(QueueItem.priority, QueueItem.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            item = result.scalar_one_or_none()
            if item is None:
                return None
            item.state = "in_progress"
            await session.flush()
            return item

    async def get(self, queue_item_id: int) -> QueueItem | None:
        async with self._db.session_scope() as session:
            return await session.get(QueueItem, queue_item_id)

    async def set_state(
        self, queue_item_id: int, state: str, *, error_message: str | None = None
    ) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(QueueItem, queue_item_id)
            if row is None:
                return
            row.state = state
            if error_message is not None:
                row.error_message = error_message

    async def set_last_download(self, queue_item_id: int, download_id: int) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(QueueItem, queue_item_id)
            if row is None:
                return
            row.last_download_id = download_id

    async def delete(self, queue_item_id: int) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(QueueItem, queue_item_id)
            if row is not None:
                await session.delete(row)
