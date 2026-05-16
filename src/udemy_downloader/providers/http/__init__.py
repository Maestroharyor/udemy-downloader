"""HTTP plumbing — plain httpx + cassette replay (spec §11.6, §18)."""

from udemy_downloader.providers.http.client import make_async_client
from udemy_downloader.providers.http.replay import (
    Cassette,
    CassetteMiss,
    CassetteResponse,
    CassetteTransport,
    load_cassettes,
)

__all__ = [
    "Cassette",
    "CassetteMiss",
    "CassetteResponse",
    "CassetteTransport",
    "load_cassettes",
    "make_async_client",
]
