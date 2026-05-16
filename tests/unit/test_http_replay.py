"""Cassette replay transport (spec §18).

Cassette miss → CassetteMiss exception in dev AND tests; never falls through
to network. Plan correction smaller fix #3.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from udemy_downloader.providers.http.replay import (
    CassetteMiss,
    CassetteTransport,
    load_cassettes,
)


@pytest.fixture
def cassette_dir(tmp_path: Path) -> Path:
    d = tmp_path / "cassettes"
    d.mkdir()
    return d


def _write_cassette(
    cassette_dir: Path,
    name: str,
    *,
    url_pattern: str,
    method: str = "GET",
    status: int = 200,
    body_inline: str | None = None,
    body_file: str | None = None,
    headers: dict[str, str] | None = None,
) -> Path:
    response: dict[str, object] = {
        "status": status,
        "headers": headers or {"content-type": "application/json"},
    }
    if body_inline is not None:
        response["body_inline"] = body_inline
    if body_file is not None:
        response["body_file"] = body_file
    cassette = {
        "request": {"method": method, "url_pattern": url_pattern, "match": "regex"},
        "response": response,
    }
    path = cassette_dir / f"{name}.json"
    path.write_text(json.dumps(cassette))
    return path


def test_loader_picks_up_all_json_files(cassette_dir: Path) -> None:
    _write_cassette(cassette_dir, "a", url_pattern="https://example.com/a")
    _write_cassette(cassette_dir, "b", url_pattern="https://example.com/b")
    cassettes = load_cassettes(cassette_dir)
    assert len(cassettes) == 2


def test_transport_serves_inline_body(cassette_dir: Path) -> None:
    _write_cassette(
        cassette_dir,
        "users",
        url_pattern=r"^https://api\.example\.com/users/.*",
        body_inline='{"id": 42}',
    )
    transport = CassetteTransport(load_cassettes(cassette_dir))
    with httpx.Client(transport=transport) as client:
        response = client.get("https://api.example.com/users/me")
    assert response.status_code == 200
    assert response.json() == {"id": 42}


def test_transport_serves_body_file(cassette_dir: Path) -> None:
    body_path = cassette_dir / "payload.json"
    body_path.write_text('{"items": [1, 2, 3]}')
    _write_cassette(
        cassette_dir,
        "items",
        url_pattern=r"^https://api\.example\.com/items.*",
        body_file="payload.json",
    )
    transport = CassetteTransport(load_cassettes(cassette_dir))
    with httpx.Client(transport=transport) as client:
        response = client.get("https://api.example.com/items?page=1")
    assert response.json() == {"items": [1, 2, 3]}


def test_cassette_miss_raises(cassette_dir: Path) -> None:
    _write_cassette(
        cassette_dir, "users", url_pattern=r"^https://api\.example\.com/users/.*", body_inline="{}"
    )
    transport = CassetteTransport(load_cassettes(cassette_dir))
    with httpx.Client(transport=transport) as client:
        with pytest.raises(CassetteMiss) as exc_info:
            client.get("https://other.example.com/missing")
        assert "no cassette" in str(exc_info.value)
        assert "https://other.example.com/missing" in str(exc_info.value)


def test_method_filtering(cassette_dir: Path) -> None:
    _write_cassette(
        cassette_dir,
        "post_only",
        url_pattern=r"^https://api\.example\.com/x$",
        method="POST",
        body_inline="{}",
    )
    transport = CassetteTransport(load_cassettes(cassette_dir))
    with httpx.Client(transport=transport) as client:
        # POST matches
        client.post("https://api.example.com/x").raise_for_status()
        # GET to the same URL: no cassette
        with pytest.raises(CassetteMiss):
            client.get("https://api.example.com/x")


def test_first_matching_cassette_wins(cassette_dir: Path) -> None:
    _write_cassette(
        cassette_dir,
        "01_specific",
        url_pattern=r"^https://api\.example\.com/users/me$",
        body_inline='{"specific": true}',
    )
    _write_cassette(
        cassette_dir,
        "02_general",
        url_pattern=r"^https://api\.example\.com/users/.*",
        body_inline='{"general": true}',
    )
    transport = CassetteTransport(load_cassettes(cassette_dir))
    with httpx.Client(transport=transport) as client:
        response = client.get("https://api.example.com/users/me")
    # Sorted by filename, the specific one comes first.
    assert response.json() == {"specific": True}


def test_response_headers_preserved(cassette_dir: Path) -> None:
    _write_cassette(
        cassette_dir,
        "headers",
        url_pattern=r"^https://api\.example\.com/x$",
        body_inline='{"ok": true}',
        headers={"content-type": "application/json", "x-custom": "yes"},
    )
    transport = CassetteTransport(load_cassettes(cassette_dir))
    with httpx.Client(transport=transport) as client:
        response = client.get("https://api.example.com/x")
    assert response.headers["x-custom"] == "yes"
