"""Pipeline orchestrator + Analysis stage.

Plan M2.3: DRM-protected lectures terminate cleanly with stream_only and the
right error_code; clear lectures transition forward (further stages are
M2.4+, but Analysis must hand off correctly).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest_asyncio

from udemy_downloader.db.engine import Database
from udemy_downloader.db.repositories import (
    CourseRepo,
    LectureRepo,
    ProviderRepo,
    QueueRepo,
)
from udemy_downloader.dtos import SessionDTO
from udemy_downloader.engine.pipeline import PipelineContext, PipelineOrchestrator
from udemy_downloader.events.bus import EventBus
from udemy_downloader.providers.http import CassetteTransport, load_cassettes
from udemy_downloader.providers.udemy import UdemyAdapter, load_registry
from udemy_downloader.services import DownloadService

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
    async with httpx.AsyncClient(transport=transport) as client:
        registry = load_registry(PACKAGE_REGISTRY)
        yield UdemyAdapter(client=client, registry=registry)


@pytest_asyncio.fixture
async def setup_lectures(db: Database) -> dict[str, int]:
    """Seed two lectures: 1001/11 (progressive, clear) and 2001/2010 (Widevine).
    Returns {'clear_qid': N, 'drm_qid': N, 'clear_lid': N, 'drm_lid': N}.
    """
    p = (await ProviderRepo(db).upsert(
        name="udemy", base_url="https://www.udemy.com", adapter_version="1.0.0", capabilities={}
    )).id

    # Course 1001 with lecture provider id 11
    course_clear = await CourseRepo(db).upsert_summary(
        provider_id=p,
        provider_course_id="1001",
        title="Clear",
        slug="clear",
        instructor=None,
        thumbnail_url=None,
        duration_seconds=None,
        lecture_count=1,
        completion_percentage=None,
        last_activity_at=None,
        enrollment_kind="purchased",
        adapter_version="1.0.0",
    )
    await CourseRepo(db).replace_structure(
        course_clear.id,
        sections=[
            {
                "title": "S",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": "11",
                        "title": "Welcome",
                        "duration_seconds": 180,
                        "position": 1,
                        "content_type": "video",
                    }
                ],
            }
        ],
    )

    # Course 2001 with lecture provider id 2010 (DRM)
    course_drm = await CourseRepo(db).upsert_summary(
        provider_id=p,
        provider_course_id="2001",
        title="DRM",
        slug="drm",
        instructor=None,
        thumbnail_url=None,
        duration_seconds=None,
        lecture_count=1,
        completion_percentage=None,
        last_activity_at=None,
        enrollment_kind="subscription",
        adapter_version="1.0.0",
    )
    await CourseRepo(db).replace_structure(
        course_drm.id,
        sections=[
            {
                "title": "S",
                "position": 1,
                "lectures": [
                    {
                        "provider_lecture_id": "2010",
                        "title": "DRM Lecture",
                        "duration_seconds": 300,
                        "position": 1,
                        "content_type": "video",
                    }
                ],
            }
        ],
    )

    course_clear_full = await CourseRepo(db).get_with_structure(course_clear.id)
    course_drm_full = await CourseRepo(db).get_with_structure(course_drm.id)
    assert course_clear_full is not None and course_drm_full is not None
    clear_lid = course_clear_full.sections[0].lectures[0].id
    drm_lid = course_drm_full.sections[0].lectures[0].id

    clear_qi = await QueueRepo(db).enqueue(lecture_id=clear_lid)
    drm_qi = await QueueRepo(db).enqueue(lecture_id=drm_lid)

    return {
        "clear_qid": clear_qi.id,
        "drm_qid": drm_qi.id,
        "clear_lid": clear_lid,
        "drm_lid": drm_lid,
    }


async def test_drm_lecture_with_empty_keystore_resolves_widevine_no_key(
    db: Database,
    adapter: UdemyAdapter,
    setup_lectures: dict[str, int],
    tmp_path: Path,
) -> None:
    """Plan M2.10.4: Widevine lectures route to Manifest stage. With an empty
    keystore, Manifest fetches the MPD, walks PSSH, and refuses cleanly with
    `widevine_no_key`. We mock the manifest stage's network dependencies
    (MPD fetch + init segment fetch) since the full DASH flow has its own
    integration test surface.
    """
    from unittest.mock import patch

    from udemy_downloader.services.course_service import CourseService
    from udemy_downloader.services.keystore_service import KeystoreService
    from udemy_downloader.services.registry_service import ProviderRegistry

    download_service = DownloadService(db, adapter_version="1.0.0")
    bus = EventBus()
    fake_registry = ProviderRegistry.__new__(ProviderRegistry)
    fake_registry._db = db
    fake_registry._provider_id = 1
    course_service = CourseService(db, fake_registry)

    storage = tmp_path / "storage"
    (storage / ".app").mkdir(parents=True)
    from udemy_downloader.config.paths import keyfile_path
    from udemy_downloader.crypto import ensure_keyfile
    ensure_keyfile(keyfile_path(storage))
    keystore = KeystoreService(storage)  # empty

    ctx = PipelineContext(
        db=db,
        adapter=adapter,
        session=SessionDTO(provider="udemy", access_token="fake"),
        download_service=download_service,
        course_service=course_service,
        event_bus=bus,
        storage_root=storage,
        keystore=keystore,
    )

    # Mock the manifest stage's network calls: a minimal MPD + an init segment
    # with a known KID. The keystore has no key for this KID → stream_only.
    fake_mpd = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" xmlns:cenc="urn:mpeg:cenc:2013" type="static" mediaPresentationDuration="PT5S" minBufferTime="PT2S">
  <Period>
    <AdaptationSet mimeType="video/mp4">
      <SegmentTemplate initialization="init_$RepresentationID$.m4s" media="seg_$RepresentationID$_$Number$.m4s" startNumber="1" timescale="1000">
        <SegmentTimeline><S t="0" d="5000"/></SegmentTimeline>
      </SegmentTemplate>
      <Representation id="v0" bandwidth="1000000" width="640" height="360" codecs="avc1.640028"/>
    </AdaptationSet>
  </Period>
</MPD>
"""
    # Init segment with a v1 PSSH carrying a KID the keystore doesn't have
    import struct
    kid = bytes.fromhex("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
    widevine = bytes.fromhex("edef8ba979d64acea3c827dcd51d21ed")
    pssh_body = b"\x01\x00\x00\x00" + widevine + struct.pack(">I", 1) + kid + struct.pack(">I", 0)
    pssh_box = struct.pack(">I", 8 + len(pssh_body)) + b"pssh" + pssh_body
    moov_box = struct.pack(">I", 8 + len(pssh_box)) + b"moov" + pssh_box
    ftyp_box = struct.pack(">I", 16) + b"ftypiso6\x00\x00\x00\x01"
    init_bytes = ftyp_box + moov_box

    original_get = adapter._client.get

    async def fake_get(url: str, *args: Any, **kwargs: Any) -> Any:
        from unittest.mock import MagicMock
        # Only intercept MPD + init segment URLs; let the lecture-detail
        # call go through the real cassette transport.
        if "cdn.example.com" in url:
            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            if url.endswith(".mpd"):
                resp.text = fake_mpd
                resp.content = fake_mpd.encode()
            else:
                resp.content = init_bytes
                resp.text = ""
            return resp
        return await original_get(url, *args, **kwargs)

    with patch.object(adapter._client, "get", side_effect=fake_get):
        orch = PipelineOrchestrator(ctx)
        download = await download_service.start_attempt(
            setup_lectures["drm_qid"], lecture_id=setup_lectures["drm_lid"]
        )
        await orch.run(download.id)

    after = await download_service.get(download.id)
    assert after is not None
    assert after.state == "stream_only"
    assert after.error_code == "widevine_no_key"

    # Lecture row drm_status remains "widevine" (raw classification).
    lec = await LectureRepo(db).get(setup_lectures["drm_lid"])
    assert lec is not None
    assert lec.drm_status == "widevine"


async def test_clear_lecture_runs_end_to_end(
    db: Database,
    adapter: UdemyAdapter,
    setup_lectures: dict[str, int],
    tmp_path: Path,
) -> None:
    """Progressive MP4 lecture: full pipeline produces a file on disk."""
    storage = tmp_path / "storage"
    storage.mkdir()
    from udemy_downloader.services.course_service import CourseService
    from udemy_downloader.services.registry_service import ProviderRegistry
    download_service = DownloadService(db, adapter_version="1.0.0")
    bus = EventBus()
    fake_registry = ProviderRegistry.__new__(ProviderRegistry)
    fake_registry._db = db
    fake_registry._provider_id = 1
    course_service = CourseService(db, fake_registry)
    ctx = PipelineContext(
        db=db,
        adapter=adapter,
        session=SessionDTO(provider="udemy", access_token="fake"),
        download_service=download_service,
        course_service=course_service,
        event_bus=bus,
        storage_root=storage,
    )
    orch = PipelineOrchestrator(ctx)
    download = await download_service.start_attempt(
        setup_lectures["clear_qid"], lecture_id=setup_lectures["clear_lid"]
    )
    await orch.run(download.id)

    after = await download_service.get(download.id)
    assert after is not None
    assert after.state == "completed"
    assert after.encryption_type == "clear"
    assert after.variant_quality == "720"
    assert after.file_path is not None
    assert Path(after.file_path).exists()  # noqa: ASYNC240
