"""Manifest stage — fetch playlist/MPD, run DRM gates, build segment URL lists.

After Plan M2.10 Decision #6:
- HLS path unchanged for clear/SAMPLE-AES (refused).
- HLS AES-128: M2.10.5 fetches the key URL with bearer auth and writes it to
  temp; this stage transitions to DECRYPTING via `needs_decrypt`.
- DASH (Widevine) path added: fetch MPD, parse, fetch init segments, walk PSSH,
  consult keystore. On miss → stream_only with `widevine_no_key`. On hit →
  persist encryption_kid, write video+audio segment URL lists, transition to
  SEGMENTING via `manifest_ready`.

Goes through `ctx.course_service` for lecture lookup; the engine never queries
repositories directly (spec §5).
"""

from __future__ import annotations

import logging
from pathlib import Path

import m3u8

from udemy_downloader.dtos import DrmStatus, StreamKind
from udemy_downloader.engine.dash import MpdShapeError, parse_mpd
from udemy_downloader.engine.hls import classify_master_playlist
from udemy_downloader.engine.pssh import widevine_kid

log = logging.getLogger(__name__)


_DRM_TO_ERROR_CODE = {
    DrmStatus.SAMPLE_AES: "sample_aes",
}


async def run_manifest(ctx, download_id: int) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return

    lecture_ctx = await ctx.course_service.get_lecture_context(download.lecture_id)
    if lecture_ctx is None:
        await ctx.download_service.mark_failed(
            download_id, error_code="lecture_missing", error_message="lecture row gone"
        )
        return

    detail = await ctx.adapter.fetch_lecture_detail(
        ctx.session, lecture_ctx.provider_course_id, lecture_ctx.provider_lecture_id
    )

    # Dispatch by stream kind.
    dash_variant = next((v for v in detail.variants if v.kind == StreamKind.DASH), None)
    if dash_variant is not None:
        await _run_manifest_dash(ctx, download_id, lecture_ctx, dash_variant)  # type: ignore[no-untyped-call]
        return

    hls_variant = next((v for v in detail.variants if v.kind == StreamKind.HLS), None)
    if hls_variant is None:
        await ctx.download_service.mark_failed(
            download_id, error_code="no_hls", error_message="no HLS variant"
        )
        return

    await _run_manifest_hls(ctx, download_id, lecture_ctx, hls_variant)  # type: ignore[no-untyped-call]


async def _run_manifest_hls(  # type: ignore[no-untyped-def]
    ctx, download_id, lecture_ctx, hls_variant
):
    response = await ctx.adapter._client.get(hls_variant.url)
    response.raise_for_status()
    master_text = response.text

    classification = classify_master_playlist(master_text)
    if classification in _DRM_TO_ERROR_CODE:
        error_code = _DRM_TO_ERROR_CODE[classification]
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code=error_code,
            error_message=f"manifest refused: {error_code}",
        )
        await ctx.course_service.update_lecture_drm(
            lecture_ctx.lecture_id,
            stream_type="hls",
            drm_status=classification.value,
        )
        return

    master = m3u8.loads(master_text, uri=hls_variant.url)
    if master.is_variant:
        best = max(master.playlists, key=lambda p: p.stream_info.bandwidth or 0)
        segment_playlist_url = best.absolute_uri or best.uri
        quality = (
            f"{best.stream_info.resolution[1]}p" if best.stream_info.resolution else "auto"
        )
    else:
        segment_playlist_url = hls_variant.url
        quality = "auto"

    seg_response = await ctx.adapter._client.get(segment_playlist_url)
    seg_response.raise_for_status()
    seg_playlist = m3u8.loads(seg_response.text, uri=segment_playlist_url)
    segment_urls = [seg.absolute_uri or seg.uri for seg in seg_playlist.segments]

    # Plan M2.10.5: scan segment playlist for AES-128 EXT-X-KEY (the master
    # may not carry the directive; it usually lives at variant level).
    seg_classification = classify_master_playlist(seg_response.text)

    await ctx.download_service.set_progress(download_id, segments_total=len(segment_urls))

    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)
    temp_dir.mkdir(parents=True, exist_ok=True)
    segments_dir = temp_dir / "segments"
    segments_dir.mkdir(exist_ok=True)
    (temp_dir / "segments.txt").write_text("\n".join(segment_urls))
    (temp_dir / "playlist.m3u8").write_text(seg_response.text)

    if seg_classification == DrmStatus.AES128_UNSUPPORTED:
        # AES-128: fetch the key URL with the user's bearer token, persist
        # the 16-byte key + first segment's IV to temp dir, transition to
        # DECRYPTING.
        key_uri, iv_hex = _extract_aes128_key_info(seg_response.text, segment_playlist_url)
        if not key_uri:
            await ctx.download_service.mark_stream_only(
                download_id,
                error_code="aes128_no_key",
                error_message="AES-128 EXT-X-KEY without URI",
            )
            return
        try:
            key_response = await ctx.adapter.authenticated_get(ctx.session, key_uri)
            key_response.raise_for_status()
            key_bytes = key_response.content
            if len(key_bytes) != 16:
                raise ValueError(f"expected 16-byte AES-128 key, got {len(key_bytes)}")
        except Exception as exc:
            await ctx.download_service.mark_stream_only(
                download_id,
                error_code="aes128_no_key",
                error_message=f"key fetch failed: {exc}",
            )
            return
        (temp_dir / "aes128.key").write_bytes(key_bytes)
        if iv_hex:
            (temp_dir / "aes128.iv").write_text(iv_hex)
        await ctx.download_service.set_variant(
            download_id, quality=quality, encryption_type="aes128"
        )
        await ctx.course_service.update_lecture_drm(
            lecture_ctx.lecture_id, stream_type="hls_aes128", drm_status="aes128_decryptable"
        )
        await ctx.download_service.transition(download_id, "manifest_ready")
        return

    # Clear HLS path.
    await ctx.download_service.set_variant(
        download_id, quality=quality, encryption_type="clear"
    )
    await ctx.download_service.transition(download_id, "manifest_ready")


def _extract_aes128_key_info(playlist_text: str, playlist_url: str) -> tuple[str | None, str | None]:
    """Pull the first AES-128 EXT-X-KEY URI and (optional) IV from a segment
    playlist. URI may be relative — resolve against `playlist_url`.
    """
    import re
    from urllib.parse import urljoin

    for raw_line in playlist_text.splitlines():
        line = raw_line.strip()
        if not line.startswith("#EXT-X-KEY"):
            continue
        if "METHOD=AES-128" not in line:
            continue
        uri_match = re.search(r'URI="([^"]+)"', line)
        iv_match = re.search(r"IV=0x([0-9A-Fa-f]+)", line)
        if uri_match is None:
            return None, None
        return urljoin(playlist_url, uri_match.group(1)), (
            iv_match.group(1) if iv_match else None
        )
    return None, None


async def _run_manifest_dash(  # type: ignore[no-untyped-def]
    ctx, download_id, lecture_ctx, dash_variant
):
    """Plan M2.10.4: DASH/Widevine path. Fetch MPD, parse, walk PSSH from
    init segment, consult keystore. Keystore miss → stream_only with
    `widevine_no_key`. Hit → persist KID, write video+audio segment URL lists,
    transition to SEGMENTING.
    """
    mpd_url = dash_variant.url
    try:
        response = await ctx.adapter._client.get(mpd_url)
        response.raise_for_status()
        mpd_text = response.text
    except Exception as exc:
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="mpd_fetch_failed",
            error_message=f"failed to fetch MPD {mpd_url}: {exc}",
        )
        return

    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)
    temp_dir.mkdir(parents=True, exist_ok=True)

    try:
        manifest = parse_mpd(mpd_text, base_url=mpd_url)
    except MpdShapeError as exc:
        log.warning("MPD shape unsupported for download %s: %s", download_id, exc)
        (temp_dir / "mpd.xml").write_text(mpd_text)
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="mpd_shape_unsupported",
            error_message=str(exc),
        )
        return

    # Pick highest-bandwidth video rep + first audio rep.
    if not manifest.video_representations:
        await ctx.download_service.mark_failed(
            download_id, error_code="no_video_rep", error_message="MPD has no video"
        )
        return
    video_rep = max(manifest.video_representations, key=lambda r: r.bandwidth)
    audio_rep = manifest.audio_representations[0] if manifest.audio_representations else None

    # Fetch the video init segment to extract the canonical KID.
    init_response = await ctx.adapter._client.get(video_rep.init_segment_url)
    init_response.raise_for_status()
    init_bytes = init_response.content
    kid_hex = widevine_kid(init_bytes)
    if not kid_hex:
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="no_widevine_pssh",
            error_message="MPD claimed Widevine but init segment has no PSSH",
        )
        return

    # Keystore lookup. Miss → clean refusal with no further segment downloads.
    keystore = ctx.keystore
    key_hex = keystore.lookup(kid_hex)
    if key_hex is None:
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="widevine_no_key",
            error_message=f"no key in keystore for KID {kid_hex}",
        )
        await ctx.course_service.update_lecture_drm(
            lecture_ctx.lecture_id, stream_type="dash", drm_status="widevine"
        )
        return

    # Have the key. Persist the KID + encryption_type, write segment lists,
    # download init segments, transition to SEGMENTING.
    await ctx.download_service.set_progress(
        download_id, segments_total=len(video_rep.segment_urls)
    )
    await ctx.download_service.set_variant(
        download_id,
        quality=f"{video_rep.height}p" if video_rep.height else "auto",
        encryption_type="widevine",
    )
    await ctx.download_service.set_encryption_kid(download_id, kid_hex)

    await ctx.course_service.update_lecture_drm(
        lecture_ctx.lecture_id,
        stream_type="dash",
        drm_status="widevine_decryptable",
    )

    # Write the init segment we already fetched + the segment URL list.
    (temp_dir / "video_init.m4s").write_bytes(init_bytes)
    (temp_dir / "video_segments.txt").write_text("\n".join(video_rep.segment_urls))

    if audio_rep is not None:
        audio_init_response = await ctx.adapter._client.get(audio_rep.init_segment_url)
        audio_init_response.raise_for_status()
        (temp_dir / "audio_init.m4s").write_bytes(audio_init_response.content)
        (temp_dir / "audio_segments.txt").write_text("\n".join(audio_rep.segment_urls))

    await ctx.download_service.transition(download_id, "manifest_ready")
