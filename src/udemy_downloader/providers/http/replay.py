"""Cassette replay transport (spec §18.2).

A custom httpx transport that matches outgoing requests against a directory
of cassettes (JSON files) and returns the recorded response. On miss, raises
`CassetteMiss` — never falls through to the network, in dev or tests
(plan correction smaller fix #3).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import httpx


class CassetteMiss(RuntimeError):
    """No cassette matches the outgoing request — never go to the network."""


@dataclass(frozen=True)
class CassetteResponse:
    status: int
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True)
class Cassette:
    method: str
    url_pattern: re.Pattern[str]
    response: CassetteResponse
    source_path: Path = field(default=Path())


def _load_one(path: Path) -> Cassette | None:
    """Load a cassette JSON. Returns None for files that aren't cassettes
    (e.g. body sidecar JSON colocated in the same directory).
    """
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or "request" not in data or "response" not in data:
        return None
    request = data["request"]
    response = data["response"]
    method = str(request.get("method", "GET")).upper()
    pattern = re.compile(request["url_pattern"])

    body_inline = response.get("body_inline")
    body_file = response.get("body_file")
    if body_inline is not None:
        body = body_inline.encode("utf-8") if isinstance(body_inline, str) else b""
    elif body_file is not None:
        body = (path.parent / body_file).read_bytes()
    else:
        body = b""

    return Cassette(
        method=method,
        url_pattern=pattern,
        response=CassetteResponse(
            status=int(response.get("status", 200)),
            headers=dict(response.get("headers", {})),
            body=body,
        ),
        source_path=path,
    )


def load_cassettes(directory: Path) -> list[Cassette]:
    """Load every `*.json` cassette under `directory`, sorted by filename.

    Sorting matters — earlier files (numeric prefixes like `01_`) win on overlap.
    Files that don't have the cassette shape (e.g. inline-body sidecars) are
    skipped silently.
    """
    if not directory.exists():
        return []
    cassettes: list[Cassette] = []
    for path in sorted(directory.glob("*.json")):
        cassette = _load_one(path)
        if cassette is not None:
            cassettes.append(cassette)
    return cassettes


class CassetteTransport(httpx.BaseTransport, httpx.AsyncBaseTransport):
    """Sync + async httpx transport. Matches the first cassette by URL+method."""

    def __init__(self, cassettes: list[Cassette]) -> None:
        self._cassettes = cassettes

    def _match(self, request: httpx.Request) -> Cassette:
        url = str(request.url)
        method = request.method.upper()
        for cassette in self._cassettes:
            if cassette.method != method:
                continue
            if cassette.url_pattern.search(url):
                return cassette
        raise CassetteMiss(
            f"no cassette found for {method} {url}; record one or add a fallback"
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        cassette = self._match(request)
        return httpx.Response(
            status_code=cassette.response.status,
            headers=cassette.response.headers,
            content=cassette.response.body,
            request=request,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        cassette = self._match(request)
        return httpx.Response(
            status_code=cassette.response.status,
            headers=cassette.response.headers,
            content=cassette.response.body,
            request=request,
        )
