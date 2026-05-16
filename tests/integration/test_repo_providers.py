"""ProviderRepo: upsert is idempotent, get_by_name returns None for missing."""

from __future__ import annotations

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import ProviderRepo


async def test_upsert_creates_new_provider(db: Database) -> None:
    repo = ProviderRepo(db)
    provider = await repo.upsert(
        name="udemy",
        base_url="https://www.udemy.com",
        adapter_version="1.0.0",
        capabilities={"catalog.list": True},
    )
    assert provider.id is not None
    assert provider.name == "udemy"


async def test_upsert_updates_existing_provider(db: Database) -> None:
    repo = ProviderRepo(db)
    p1 = await repo.upsert(
        name="udemy",
        base_url="https://www.udemy.com",
        adapter_version="1.0.0",
        capabilities={"catalog.list": True},
    )
    p2 = await repo.upsert(
        name="udemy",
        base_url="https://www.udemy.com",
        adapter_version="1.0.1",
        capabilities={"catalog.list": True, "stream.hls": True},
    )
    assert p2.id == p1.id
    assert p2.adapter_version == "1.0.1"
    assert "stream.hls" in p2.capabilities_json


async def test_get_by_name_missing_returns_none(db: Database) -> None:
    repo = ProviderRepo(db)
    assert await repo.get_by_name("nonexistent") is None


async def test_get_by_name_returns_record(db: Database) -> None:
    repo = ProviderRepo(db)
    await repo.upsert(
        name="udemy",
        base_url="https://www.udemy.com",
        adapter_version="1.0.0",
        capabilities={},
    )
    found = await repo.get_by_name("udemy")
    assert found is not None
    assert found.name == "udemy"
