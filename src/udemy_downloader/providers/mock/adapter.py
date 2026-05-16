"""MockProvider — UdemyAdapter with the cassette transport pinned.

Plan §7.3: cassette-backed, not hand-coded data. Reuses the real parser path
so the cassettes are the single source of truth for "what does Udemy look
like?". The session token is ignored — tests don't authenticate against
Udemy, they just exercise the parsers and DTO flow.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from udemy_downloader.providers.http import CassetteTransport, load_cassettes
from udemy_downloader.providers.udemy import UdemyAdapter, load_registry

_PACKAGE_REGISTRY = (
    Path(__file__).resolve().parents[1] / "udemy" / "endpoint_registry.json"
)


@asynccontextmanager
async def build_mock_provider(
    cassette_dir: Path,
) -> AsyncIterator[UdemyAdapter]:
    """Yield a UdemyAdapter wired to the given cassette directory."""
    transport = CassetteTransport(load_cassettes(cassette_dir))
    async with httpx.AsyncClient(transport=transport, follow_redirects=True) as client:
        registry = load_registry(_PACKAGE_REGISTRY)
        yield UdemyAdapter(client=client, registry=registry)
