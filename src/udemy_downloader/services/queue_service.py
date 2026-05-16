"""Queue service — the only path workers use to enqueue/claim/transition queue
items. Workers never touch QueueRepo directly (plan correction #2, spec §5).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Lecture, QueueItem, Section
from udemy_downloader.db.repositories import QueueRepo
from udemy_downloader.state import QueueSM, QueueStates


class QueueService:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._repo = QueueRepo(db)

    async def enqueue_lecture(
        self, lecture_id: int, *, priority: int = 3
    ) -> QueueItem:
        return await self._repo.enqueue(lecture_id=lecture_id, priority=priority)

    async def enqueue_section(self, section_id: int) -> list[QueueItem]:
        async with self._db.session_scope() as session:
            section = await session.scalar(
                select(Section)
                .where(Section.id == section_id)
                .options(selectinload(Section.lectures))
            )
            if section is None:
                return []
            lectures = list(section.lectures)
        items = []
        for lec in lectures:
            items.append(await self._repo.enqueue(lecture_id=lec.id))
        return items

    async def enqueue_course(self, course_id: int) -> list[QueueItem]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Lecture)
                .join(Section, Lecture.section_id == Section.id)
                .where(Section.course_id == course_id)
                .order_by(Section.position, Lecture.position)
            )
            lectures = list(result.scalars().all())
        items = []
        for lec in lectures:
            items.append(await self._repo.enqueue(lecture_id=lec.id))
        return items

    async def claim_next(self) -> QueueItem | None:
        """Workers call this. Atomically transitions pending → in_progress."""
        return await self._repo.claim_next_pending()

    async def mark_completed(self, queue_item_id: int) -> None:
        item = await self._repo.get(queue_item_id)
        if item is None:
            return
        new_state = QueueSM.transition(QueueStates(item.state), "complete")
        await self._repo.set_state(queue_item_id, new_state.value)

    async def mark_failed(self, queue_item_id: int, *, reason: str) -> None:
        item = await self._repo.get(queue_item_id)
        if item is None:
            return
        new_state = QueueSM.transition(QueueStates(item.state), "fail")
        await self._repo.set_state(queue_item_id, new_state.value, error_message=reason)

    async def list_visible(self) -> list[QueueItem]:
        return await self._repo.list_all(limit=200)

    async def set_last_download(self, queue_item_id: int, download_id: int) -> None:
        await self._repo.set_last_download(queue_item_id, download_id)
