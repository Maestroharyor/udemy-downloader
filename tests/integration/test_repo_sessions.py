"""SessionRepo: encrypted-payload storage, state transitions, listing."""

from __future__ import annotations

import pytest_asyncio

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import ProviderRepo, SessionRepo


@pytest_asyncio.fixture
async def provider_id(db: Database) -> int:
    provider = await ProviderRepo(db).upsert(
        name="udemy",
        base_url="https://www.udemy.com",
        adapter_version="1.0.0",
        capabilities={},
    )
    return provider.id


async def test_create_session_persists_encrypted_payload(
    db: Database, provider_id: int
) -> None:
    repo = SessionRepo(db)
    session = await repo.create(
        provider_id=provider_id,
        encrypted_payload=b"\x00\x01\x02ciphertext",
        account_email="user@example.com",
        expires_at_estimate=None,
    )
    assert session.id is not None
    assert session.encrypted_payload == b"\x00\x01\x02ciphertext"
    assert session.state == "active"


async def test_list_active_excludes_expired(db: Database, provider_id: int) -> None:
    repo = SessionRepo(db)
    s1 = await repo.create(
        provider_id=provider_id,
        encrypted_payload=b"a",
        account_email="a@x",
        expires_at_estimate=None,
    )
    s2 = await repo.create(
        provider_id=provider_id,
        encrypted_payload=b"b",
        account_email="b@x",
        expires_at_estimate=None,
    )
    await repo.set_state(s2.id, "expired")

    active = await repo.list_active(provider_id)
    assert [s.id for s in active] == [s1.id]


async def test_set_state_no_op_for_missing_id(db: Database) -> None:
    repo = SessionRepo(db)
    # Should not raise even though id 999 doesn't exist
    await repo.set_state(999, "expired")


async def test_delete_removes_row(db: Database, provider_id: int) -> None:
    repo = SessionRepo(db)
    session = await repo.create(
        provider_id=provider_id,
        encrypted_payload=b"x",
        account_email=None,
        expires_at_estimate=None,
    )
    await repo.delete(session.id)
    assert await repo.get(session.id) is None
