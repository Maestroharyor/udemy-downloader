"""Test fixtures shared across unit/integration/e2e."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio

from udemy_downloader.config.settings import get_settings
from udemy_downloader.db.engine import Database
from udemy_downloader.events.bus import reset_event_bus

CASSETTE_DIR = Path(__file__).parent / "cassettes" / "udemy"


@pytest.fixture(autouse=True)
def _isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Every test gets a fresh STORAGE_ROOT — no pollution across tests.
    Replay mode is forced; the lifespan in app.py reads CASSETTE_DIR env var.
    """
    storage = tmp_path / "storage"
    monkeypatch.setenv("STORAGE_ROOT", str(storage))
    monkeypatch.setenv("PROVIDER_MODE", "replay")
    monkeypatch.setenv("CASSETTE_DIR", str(CASSETTE_DIR))
    # Reset the cached settings so the env vars take effect.
    get_settings.cache_clear()
    reset_event_bus()
    yield storage
    get_settings.cache_clear()
    reset_event_bus()


@pytest.fixture
def storage_root(_isolated_storage: Path) -> Path:
    return _isolated_storage


@pytest_asyncio.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    """Function-scoped DB on a tmp file (so WAL pragma actually applies; in-memory
    SQLite ignores journal_mode). Disposed after each test for full isolation.
    """
    db_file = tmp_path / "test.db"
    database = Database(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await database.initialise()
    try:
        yield database
    finally:
        await database.close()
