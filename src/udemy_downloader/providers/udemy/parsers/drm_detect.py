"""DRM classifier — the scope gate.

Two functions:
  - `classify_lecture_asset(json)` — works on the lecture-detail JSON; decides
    stream_only-vs-playable before any media is fetched.
  - `classify_master_playlist(text)` — runs after the master playlist is fetched
    in the Manifest stage, refining a `AES128_PENDING_MANIFEST` classification
    to `CLEAR`, `AES128_UNSUPPORTED`, or `SAMPLE_AES`.

Plan correction #3 + spec §10.1.
"""

from __future__ import annotations

from typing import Any

from udemy_downloader.dtos import DrmStatus

# Token forms we treat as "yes"
_TRUTHY = {True, "true", "True", "1"}


def classify_lecture_asset(asset_json: dict[str, Any]) -> DrmStatus:
    """First-pass classifier on the JSON. Conservative: any DASH or DRM flag → refuse."""
    if asset_json.get("course_is_drmed") in _TRUTHY:
        return DrmStatus.WIDEVINE

    media_sources = asset_json.get("media_sources") or []
    for ms in media_sources:
        ms_type = (ms.get("type") or "").lower()
        ms_src = (ms.get("src") or "").lower()
        if "dash" in ms_type or ms_type.endswith("/xml") or ".mpd" in ms_src:
            return DrmStatus.WIDEVINE

    stream_urls = (asset_json.get("stream_urls") or {}).get("Video") or []

    # Progressive MP4: the most usable kind.
    has_progressive_mp4 = any(
        (entry.get("type") or "").lower() in {"video/mp4", "mp4"}
        for entry in stream_urls
    )
    if has_progressive_mp4:
        return DrmStatus.CLEAR

    # HLS in stream_urls
    has_hls_stream_urls = any(
        "mpegurl" in (entry.get("type") or "").lower() or ".m3u8" in (entry.get("file") or "")
        for entry in stream_urls
    )

    # HLS in media_sources (not DASH — already handled above)
    has_hls_media_source = any(
        "mpegurl" in (ms.get("type") or "").lower() or ".m3u8" in (ms.get("src") or "")
        for ms in media_sources
    )

    if has_hls_stream_urls or has_hls_media_source:
        # Encryption type unknown until we fetch the master playlist.
        return DrmStatus.AES128_PENDING_MANIFEST

    return DrmStatus.NO_STREAM


def classify_master_playlist(playlist_text: str) -> DrmStatus:
    """Refine a pending classification by scanning the master playlist.

    Conservative: only acts on explicit EXT-X-KEY signals.
    """
    for raw_line in playlist_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("#EXT-X-KEY"):
            continue
        if "METHOD=NONE" in line:
            continue
        if "METHOD=AES-128" in line:
            return DrmStatus.AES128_UNSUPPORTED
        if "METHOD=SAMPLE-AES" in line:
            return DrmStatus.SAMPLE_AES
    return DrmStatus.CLEAR
