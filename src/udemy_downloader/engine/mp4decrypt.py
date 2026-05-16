"""Bento4 `mp4decrypt` subprocess wrapper.

Plan M2.10.2. Mirrors `engine/ffmpeg.py` (function signatures, missing-tool
sentinel) but **deliberately diverges from FFmpeg's startup-block behavior**:

  - FFmpeg is required for *every* lecture, so its absence refuses queue startup.
  - `mp4decrypt` is only needed for the subset of lectures that are DRM-encrypted,
    so its absence is NOT a startup-time error. The per-lecture dispatch in the
    Decrypt stage handles the missing-tool case with a clean `error_code=
    mp4decrypt_missing` so other queue items continue.

`MP4DECRYPT_PATH` env override paralleling `FFMPEG_PATH`.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
from collections.abc import Mapping
from pathlib import Path

log = logging.getLogger(__name__)


def find_mp4decrypt(explicit_path: str = "") -> str | None:
    """Return the absolute path to mp4decrypt, or None if not found."""
    if explicit_path:
        return explicit_path if Path(explicit_path).exists() else None
    return shutil.which("mp4decrypt")


class Mp4DecryptMissing(RuntimeError):
    """`mp4decrypt` is not on PATH; the lecture cannot be decrypted."""


async def decrypt_fragmented_mp4(
    *,
    mp4decrypt_path: str,
    keys: Mapping[str, str],   # kid_hex -> key_hex
    input_path: Path,
    output_path: Path,
    log_path: Path,
) -> None:
    """Run `mp4decrypt --key KID:KEY input.mp4 output.mp4`.

    `keys` may contain multiple KID:key pairs — useful when the CENC MP4 has
    separate video and audio tracks with different KIDs.
    """
    cmd = [mp4decrypt_path]
    for kid, key in keys.items():
        cmd += ["--key", f"{kid}:{key}"]
    cmd += [str(input_path), str(output_path)]
    log.info("running mp4decrypt: %s", " ".join(cmd))
    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await process.communicate()
    log_path.write_bytes(stderr or b"")  # noqa: ASYNC240 — small write
    if process.returncode != 0:
        raise RuntimeError(
            f"mp4decrypt exit {process.returncode}: see {log_path}"
        )
