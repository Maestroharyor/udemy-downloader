"""Provider repository — only layer that issues SQL for `providers` table."""

from __future__ import annotations

import json

from sqlalchemy import select

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Provider


class ProviderRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(
        self,
        *,
        name: str,
        base_url: str,
        adapter_version: str,
        capabilities: dict[str, object],
    ) -> Provider:
        async with self._db.write_scope() as session:
            existing = await session.scalar(select(Provider).where(Provider.name == name))
            if existing is None:
                provider = Provider(
                    name=name,
                    base_url=base_url,
                    adapter_version=adapter_version,
                    capabilities_json=json.dumps(capabilities, sort_keys=True),
                )
                session.add(provider)
                await session.flush()
                return provider
            existing.base_url = base_url
            existing.adapter_version = adapter_version
            existing.capabilities_json = json.dumps(capabilities, sort_keys=True)
            return existing

    async def get_by_name(self, name: str) -> Provider | None:
        async with self._db.session_scope() as session:
            row: Provider | None = await session.scalar(
                select(Provider).where(Provider.name == name)
            )
            return row
