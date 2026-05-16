"""MockProvider — UdemyAdapter pinned to cassette transport.

Used by e2e tests; should walk the real parsers so cassette ↔ parser drift is
caught (plan §7.3).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio

from udemy_downloader.dtos import DrmStatus, SessionDTO
from udemy_downloader.providers.mock import build_mock_provider

CASSETTE_DIR = Path(__file__).parent.parent / "cassettes" / "udemy"


@pytest_asyncio.fixture
async def mock_provider() -> AsyncIterator[tuple[object, SessionDTO]]:
    async with build_mock_provider(CASSETTE_DIR) as adapter:
        yield adapter, SessionDTO(provider="udemy", access_token="ignored")


async def test_mock_validate_session_always_succeeds(
    mock_provider: tuple[object, SessionDTO],
) -> None:
    adapter, session = mock_provider
    result = await adapter.validate_session(session)  # type: ignore[attr-defined]
    assert result.ok is True


async def test_mock_list_catalog_merges_endpoints(
    mock_provider: tuple[object, SessionDTO],
) -> None:
    adapter, session = mock_provider
    summaries = [s async for s in adapter.list_catalog(session)]  # type: ignore[attr-defined]
    assert {s.provider_course_id for s in summaries} == {"1001", "1002", "2001"}


async def test_mock_fetch_lecture_detail_returns_drm_status(
    mock_provider: tuple[object, SessionDTO],
) -> None:
    adapter, session = mock_provider
    detail = await adapter.fetch_lecture_detail(session, "2001", "2010")  # type: ignore[attr-defined]
    assert detail.drm_status == DrmStatus.WIDEVINE
