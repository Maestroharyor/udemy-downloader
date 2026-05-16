"""HTTP client factory.

Plain `httpx.AsyncClient` — no TLS impersonation per spec §11.6 and the
locked plan decision. In `PROVIDER_MODE=replay`, swap in `CassetteTransport`.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from udemy_downloader.config.settings import AppSettings, ProviderMode
from udemy_downloader.providers.http.replay import CassetteTransport, load_cassettes

DEFAULT_USER_AGENT = "udemy-offline-manager/0.1.0 (+local-only)"
DEFAULT_TIMEOUT = httpx.Timeout(connect=10, read=30, write=10, pool=10)


def make_async_client(
    settings: AppSettings,
    *,
    cassette_dir: Path | None = None,
    base_headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    """Build an httpx.AsyncClient configured per the locked decisions.

    - In `live` mode: plain httpx, honest UA, no TLS impersonation (§11.6).
    - In `replay` mode: cassette transport pinned to `cassette_dir`.
    """
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    if base_headers:
        headers.update(base_headers)

    transport: httpx.AsyncBaseTransport | None = None
    if settings.provider_mode == ProviderMode.REPLAY:
        if cassette_dir is None:
            raise RuntimeError("PROVIDER_MODE=replay requires a cassette_dir")
        transport = CassetteTransport(load_cassettes(cassette_dir))

    return httpx.AsyncClient(
        headers=headers,
        timeout=DEFAULT_TIMEOUT,
        transport=transport,
        follow_redirects=True,
    )
