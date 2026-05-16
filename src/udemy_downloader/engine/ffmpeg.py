"""ffmpeg subprocess helpers.

Detection at startup; the queue refuses to start if ffmpeg is missing
(spec §11 + plan).
"""

from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)


def find_ffmpeg(explicit_path: str = "") -> str | None:
    """Return the absolute path to ffmpeg, or None if not found."""
    if explicit_path:
        if Path(explicit_path).exists():
            return explicit_path
        return None
    return shutil.which("ffmpeg")


class FFmpegMissing(RuntimeError):
    """ffmpeg not on PATH; queue cannot start."""


async def remux_hls_to_mp4(
    *,
    ffmpeg_path: str,
    playlist_path: Path,
    output_path: Path,
    log_path: Path,
) -> None:
    """Remux a local HLS playlist (referencing local .ts files) to a single .mp4.

    `-c copy` keeps the original codec; `-bsf:a aac_adtstoasc` is needed when
    the segments are AAC-in-MPEG-TS so the output is a valid MP4 audio track.
    """
    cmd = [
        ffmpeg_path,
        "-y",
        "-allowed_extensions", "ALL",
        "-protocol_whitelist", "file,http,https,tcp,tls",
        "-i", str(playlist_path),
        "-c", "copy",
        "-bsf:a", "aac_adtstoasc",
        str(output_path),
    ]
    log.info("running ffmpeg: %s", " ".join(cmd))
    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await process.communicate()
    log_path.write_bytes(stderr or b"")  # noqa: ASYNC240 — small write, sync is fine
    if process.returncode != 0:
        raise RuntimeError(
            f"ffmpeg exit {process.returncode}: see {log_path}"
        )
