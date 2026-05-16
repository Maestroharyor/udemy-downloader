"""Session repository — encrypted-payload storage for provider sessions."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Session


class SessionRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(
        self,
        *,
        provider_id: int,
        encrypted_payload: bytes,
        account_email: str | None,
        expires_at_estimate: datetime | None,
        state: str = "active",
    ) -> Session:
        async with self._db.write_scope() as session:
            row = Session(
                provider_id=provider_id,
                encrypted_payload=encrypted_payload,
                account_email=account_email,
                expires_at_estimate=expires_at_estimate,
                state=state,
            )
            session.add(row)
            await session.flush()
            return row

    async def list_active(self, provider_id: int) -> list[Session]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Session)
                .where(Session.provider_id == provider_id, Session.state == "active")
                .order_by(Session.created_at.desc())
            )
            return list(result.scalars().all())

    async def get(self, session_id: int) -> Session | None:
        async with self._db.session_scope() as session:
            return await session.get(Session, session_id)

    async def set_state(self, session_id: int, state: str) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Session, session_id)
            if row is None:
                return
            row.state = state

    async def delete(self, session_id: int) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Session, session_id)
            if row is not None:
                await session.delete(row)
