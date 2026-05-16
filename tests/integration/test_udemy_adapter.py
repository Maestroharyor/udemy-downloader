"""UdemyAdapter end-to-end against cassettes.

Validates the full read-only flow: validate_session, list_catalog (merging two
endpoints + dedup), fetch_structure, fetch_lecture_detail with DRM gating.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from udemy_downloader.dtos import DrmStatus, SessionDTO
from udemy_downloader.providers.http import CassetteTransport, load_cassettes
from udemy_downloader.providers.udemy import UdemyAdapter, load_registry

CASSETTE_DIR = Path(__file__).parent.parent / "cassettes" / "udemy"
PACKAGE_REGISTRY = (
    Path(__file__).parent.parent.parent
    / "src"
    / "udemy_downloader"
    / "providers"
    / "udemy"
    / "endpoint_registry.json"
)


@pytest_asyncio.fixture
async def adapter() -> AsyncIterator[UdemyAdapter]:
    transport = CassetteTransport(load_cassettes(CASSETTE_DIR))
    async with httpx.AsyncClient(transport=transport, follow_redirects=True) as client:
        registry = load_registry(PACKAGE_REGISTRY)
        yield UdemyAdapter(client=client, registry=registry)


@pytest.fixture
def session() -> SessionDTO:
    return SessionDTO(provider="udemy", access_token="fake-token")


async def test_validate_session_returns_ok_for_200(
    adapter: UdemyAdapter, session: SessionDTO
) -> None:
    result = await adapter.validate_session(session)
    assert result.ok is True


async def test_list_catalog_merges_both_endpoints_and_dedups(
    adapter: UdemyAdapter, session: SessionDTO
) -> None:
    summaries = [s async for s in adapter.list_catalog(session)]
    # 2 from subscribed (1001, 1002) + 2 from subscription (1002, 2001) = 3 unique
    ids = [s.provider_course_id for s in summaries]
    assert ids == ["1001", "1002", "2001"]
    # Subscribed wins on dedup (it appears first), so 1002 stays "purchased"
    by_id = {s.provider_course_id: s for s in summaries}
    assert by_id["1001"].enrollment_kind == "purchased"
    assert by_id["1002"].enrollment_kind == "purchased"
    assert by_id["2001"].enrollment_kind == "subscription"


async def test_fetch_structure_returns_sections_and_lectures(
    adapter: UdemyAdapter, session: SessionDTO
) -> None:
    structure = await adapter.fetch_structure(session, "1001")
    assert structure.provider_course_id == "1001"
    assert len(structure.sections) == 2
    assert structure.sections[0].title == "Getting started"
    assert [lec.title for lec in structure.sections[0].lectures] == ["Welcome", "Setup tools"]
    assert structure.sections[1].title == "Foundations"


async def test_fetch_lecture_detail_progressive_returns_clear(
    adapter: UdemyAdapter, session: SessionDTO
) -> None:
    detail = await adapter.fetch_lecture_detail(session, "1001", "11")
    assert detail.title == "Welcome"
    assert detail.drm_status == DrmStatus.CLEAR
    assert len(detail.variants) == 1
    assert detail.variants[0].url == "https://cdn.example.com/v/720.mp4"


async def test_fetch_lecture_detail_drm_returns_widevine_with_dash_variant(
    adapter: UdemyAdapter, session: SessionDTO
) -> None:
    """Plan M2.10 Decision #6: Widevine lectures emit DASH variants for the
    Manifest stage to follow. Variant URL is the MPD URL.
    """
    detail = await adapter.fetch_lecture_detail(session, "2001", "2010")
    assert detail.drm_status == DrmStatus.WIDEVINE
    assert len(detail.variants) >= 1
    from udemy_downloader.dtos import StreamKind
    assert detail.variants[0].kind == StreamKind.DASH


async def test_capabilities_match_locked_decisions(adapter: UdemyAdapter) -> None:
    """Plan M2.10 Decision #6: Widevine + DASH flipped True. SAMPLE-AES stays False."""
    cap = adapter.capabilities
    assert cap["stream.progressive_mp4"] is True
    assert cap["stream.hls_unencrypted"] is True
    assert cap["stream.hls_aes128"] is True
    assert cap["stream.hls_sample_aes"] is False
    assert cap["stream.dash"] is True             # M2.10: Widevine transport
    assert cap["stream.drm_widevine"] is True     # M2.10: keystore-driven
    assert cap["auth.manual_paste"] is True
    assert cap["auth.cookie_db_read"] is False
    assert cap["auth.playwright_login"] is False
