"""DB engine: WAL pragma applied, integrity check, write lock serializes,
session_scope rollback on error.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from udemy_downloader.db.engine import Database, DatabaseClosed, IntegrityCheckFailed
from udemy_downloader.db.models import Provider


async def test_wal_mode_enabled(db: Database) -> None:
    async with db.session_scope() as session:
        result = await session.execute(text("PRAGMA journal_mode"))
        assert result.scalar() == "wal"


async def test_foreign_keys_enabled(db: Database) -> None:
    async with db.session_scope() as session:
        result = await session.execute(text("PRAGMA foreign_keys"))
        assert result.scalar() == 1


async def test_integrity_check_passes_on_fresh_db(db: Database) -> None:
    await db.integrity_check()


def test_integrity_check_failed_is_runtime_error_subclass() -> None:
    """Sanity: callers can `except RuntimeError` to catch any startup-blocker."""
    assert issubclass(IntegrityCheckFailed, RuntimeError)


async def test_write_scope_commits_on_success(db: Database) -> None:
    async with db.write_scope() as session:
        session.add(
            Provider(name="udemy", base_url="https://www.udemy.com", adapter_version="1.0.0")
        )
    async with db.session_scope() as session:
        result = await session.execute(text("SELECT COUNT(*) FROM providers"))
        assert result.scalar() == 1


async def test_write_scope_rolls_back_on_error(db: Database) -> None:
    with pytest.raises(RuntimeError):
        async with db.write_scope() as session:
            session.add(
                Provider(
                    name="udemy", base_url="https://www.udemy.com", adapter_version="1.0.0"
                )
            )
            await session.flush()
            raise RuntimeError("simulated failure")
    async with db.session_scope() as session:
        result = await session.execute(text("SELECT COUNT(*) FROM providers"))
        assert result.scalar() == 0


async def test_write_lock_serializes_writers(db: Database) -> None:
    """Two concurrent writers must serialize through the write lock — no SQLITE_BUSY."""
    order: list[str] = []

    async def writer(label: str, sleep: float) -> None:
        async with db.write_scope() as session:
            order.append(f"{label}-start")
            await asyncio.sleep(sleep)
            session.add(
                Provider(
                    name=f"prov-{label}",
                    base_url="https://example.com",
                    adapter_version="1.0.0",
                )
            )
            order.append(f"{label}-end")

    await asyncio.gather(writer("A", 0.05), writer("B", 0.0))
    # The second writer cannot interleave between A's start/end.
    assert order in (
        ["A-start", "A-end", "B-start", "B-end"],
        ["B-start", "B-end", "A-start", "A-end"],
    )


async def test_uninitialised_database_raises() -> None:
    db = Database("sqlite+aiosqlite:///:memory:")
    with pytest.raises(DatabaseClosed):
        _ = db.engine
