"""Async SQLAlchemy engine wrapper with WAL pragma + write lock.

Spec §23: WAL mode, single application-level write lock to prevent
SQLITE_BUSY under contention. Exposes:
  - `init_engine(url)` — create the async engine, schema, indices.
  - `session_scope()` — read-only async session.
  - `write_scope()` — async session under the write lock.
  - `integrity_check()` — `PRAGMA integrity_check` at startup.

The MVP does not run alembic at startup (the schema is fully defined by
`Base.metadata` and we are pre-1.0). When schema needs to change, we add an
alembic revision and switch startup to `alembic upgrade head`.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from udemy_downloader.db.models import Base


class DatabaseClosed(RuntimeError):
    pass


class IntegrityCheckFailed(RuntimeError):
    pass


class Database:
    def __init__(self, url: str) -> None:
        self._url = url
        self._engine: AsyncEngine | None = None
        self._sessionmaker: async_sessionmaker[AsyncSession] | None = None
        self._write_lock = asyncio.Lock()

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            raise DatabaseClosed("Database not initialised")
        return self._engine

    async def initialise(self) -> None:
        """Create engine, enable WAL, ensure schema."""
        connect_args: dict[str, Any] = {}
        # SQLite-specific tuning
        if self._url.startswith("sqlite"):
            connect_args["timeout"] = 30

        self._engine = create_async_engine(
            self._url,
            future=True,
            connect_args=connect_args,
        )

        if self._url.startswith("sqlite"):
            self._install_sqlite_pragmas(self._engine)

        self._sessionmaker = async_sessionmaker(
            self._engine, expire_on_commit=False, class_=AsyncSession
        )

        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    @staticmethod
    def _install_sqlite_pragmas(engine: AsyncEngine) -> None:
        """Set WAL mode and FK enforcement on every connection."""

        @event.listens_for(engine.sync_engine, "connect")
        def _set_pragmas(dbapi_conn: Any, _record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode = WAL")
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA synchronous = NORMAL")
            cursor.close()

    async def integrity_check(self) -> None:
        """Spec §15.5: integrity check on startup. Raises if SQLite reports issues."""
        async with self.session_scope() as session:
            result = await session.execute(text("PRAGMA integrity_check"))
            row = result.first()
            if row is None or row[0] != "ok":
                raise IntegrityCheckFailed(f"PRAGMA integrity_check returned {row}")

    @asynccontextmanager
    async def session_scope(self) -> AsyncIterator[AsyncSession]:
        if self._sessionmaker is None:
            raise DatabaseClosed("Database not initialised")
        async with self._sessionmaker() as session:
            yield session

    @asynccontextmanager
    async def write_scope(self) -> AsyncIterator[AsyncSession]:
        """Get a session under the application-level write lock.

        All writers go through this. Readers may use `session_scope()`.
        """
        async with self._write_lock, self.session_scope() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._sessionmaker = None


_db: Database | None = None


def get_db() -> Database:
    if _db is None:
        raise DatabaseClosed("call init_db() first")
    return _db


async def init_db(db_path: Path | str) -> Database:
    """Initialise the process-wide DB. Idempotent across `reset_db`."""
    global _db
    url = (
        f"sqlite+aiosqlite:///{db_path.as_posix()}" if isinstance(db_path, Path) else db_path
    )
    _db = Database(url)
    await _db.initialise()
    return _db


async def reset_db() -> None:
    global _db
    if _db is not None:
        await _db.close()
        _db = None
