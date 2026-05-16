"""EndpointStateRepo: success resets failure count, failure increments."""

from __future__ import annotations

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import EndpointStateRepo


async def test_first_success_creates_row(db: Database) -> None:
    repo = EndpointStateRepo(db)
    await repo.record_success("catalog_subscribed", status_code=200, parser_version="v1")
    row = await repo.get("catalog_subscribed")
    assert row is not None
    assert row.consecutive_failures == 0
    assert row.last_status_code == 200
    assert row.current_parser_version == "v1"


async def test_failure_increments_counter(db: Database) -> None:
    repo = EndpointStateRepo(db)
    n1 = await repo.record_failure("catalog_subscribed", status_code=500)
    n2 = await repo.record_failure("catalog_subscribed", status_code=503)
    n3 = await repo.record_failure("catalog_subscribed", status_code=None)
    assert n1 == 1
    assert n2 == 2
    assert n3 == 3


async def test_success_resets_failure_counter(db: Database) -> None:
    repo = EndpointStateRepo(db)
    await repo.record_failure("catalog_subscribed", status_code=500)
    await repo.record_failure("catalog_subscribed", status_code=500)
    await repo.record_success("catalog_subscribed", status_code=200)
    row = await repo.get("catalog_subscribed")
    assert row is not None
    assert row.consecutive_failures == 0


async def test_get_unknown_endpoint_returns_none(db: Database) -> None:
    repo = EndpointStateRepo(db)
    assert await repo.get("never_recorded") is None
