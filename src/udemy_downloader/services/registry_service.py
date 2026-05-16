"""ProviderRegistry — process-wide cache of adapter instances + DB upserts.

Builds a UdemyAdapter (live or cassette-backed depending on PROVIDER_MODE),
ensures the corresponding `providers` row exists, and returns the adapter on
demand. Routes and services use this rather than constructing adapters
themselves.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import httpx

from udemy_downloader.config.paths import endpoint_registry_path
from udemy_downloader.config.settings import AppSettings
from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import ProviderRepo
from udemy_downloader.providers.http import make_async_client
from udemy_downloader.providers.udemy import UDEMY_CAPABILITIES, UdemyAdapter, load_registry

_BUNDLED_REGISTRY = (
    Path(__file__).resolve().parent.parent
    / "providers"
    / "udemy"
    / "endpoint_registry.json"
)


class ProviderRegistry:
    def __init__(self, settings: AppSettings, db: Database, *, cassette_dir: Path | None = None):
        self._settings = settings
        self._db = db
        self._cassette_dir = cassette_dir
        self._adapter: UdemyAdapter | None = None
        self._client: httpx.AsyncClient | None = None
        self._provider_id: int | None = None

    async def initialise(self) -> int:
        """Copy bundled endpoint registry if missing, build adapter, upsert provider row.
        Returns the provider DB id.
        """
        # Copy bundled endpoint_registry.json on first launch.
        target = endpoint_registry_path(self._settings.storage_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy(_BUNDLED_REGISTRY, target)
        registry = load_registry(target)

        self._client = make_async_client(self._settings, cassette_dir=self._cassette_dir)
        self._adapter = UdemyAdapter(client=self._client, registry=registry)

        provider = await ProviderRepo(self._db).upsert(
            name="udemy",
            base_url="https://www.udemy.com",
            adapter_version=registry.adapter_version,
            capabilities=dict(UDEMY_CAPABILITIES),
        )
        self._provider_id = provider.id
        return provider.id

    @property
    def adapter(self) -> UdemyAdapter:
        if self._adapter is None:
            raise RuntimeError("ProviderRegistry not initialised")
        return self._adapter

    @property
    def provider_id(self) -> int:
        if self._provider_id is None:
            raise RuntimeError("ProviderRegistry not initialised")
        return self._provider_id

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
