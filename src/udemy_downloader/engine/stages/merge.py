"""Merge stage — ffmpeg remux for HLS, plain rename for progressive."""

from __future__ import annotations

import logging
from pathlib import Path

from udemy_downloader.engine.ffmpeg import remux_hls_to_mp4

log = logging.getLogger(__name__)


async def run_merge(ctx, download_id: int) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return
    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)
    merged = temp_dir / "merged.mp4"
    progressive_video = temp_dir / "video.mp4"

    # Plan M2.10.4 β-shape: Decrypt stage writes `merged.mp4` directly for
    # Widevine, so the merge stage just passes through.
    if merged.exists():
        await ctx.download_service.transition(download_id, "merged")
        return

    if progressive_video.exists():
        # Progressive — already a complete .mp4. Move into place at finalize.
        progressive_video.rename(merged)
        await ctx.download_service.transition(download_id, "merged")
        return

    # HLS — invoke ffmpeg to remux into a single .mp4.
    ffmpeg_path = ctx.ffmpeg_path
    if not ffmpeg_path:
        await ctx.download_service.mark_failed(
            download_id, error_code="ffmpeg_missing", error_message="ffmpeg not on PATH"
        )
        return

    playlist = temp_dir / "playlist.local.m3u8"
    output = merged  # `merged.mp4` defined at top of function
    log_path = temp_dir / "ffmpeg.log"
    try:
        await remux_hls_to_mp4(
            ffmpeg_path=ffmpeg_path,
            playlist_path=playlist,
            output_path=output,
            log_path=log_path,
        )
    except Exception as exc:
        log.exception("ffmpeg merge failed for %s", download_id)
        await ctx.download_service.mark_failed(
            download_id, error_code="merge_failed", error_message=str(exc)
        )
        return

    await ctx.download_service.transition(download_id, "merged")
