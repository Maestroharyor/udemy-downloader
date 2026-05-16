"""Decrypt stage (Plan M2.10 Decision F).

Single stage file, dispatches on `encryption_type`:

- `widevine` → β-shape decrypt:
    1. FFmpeg #1: mux encrypted_video.mp4 + encrypted_audio.mp4 into a single
       multi-track CENC MP4 (`encrypted_av.mp4`) with `-c copy`.
    2. mp4decrypt: decrypt the multi-track CENC MP4 in one shot, output to
       `decrypted.mp4`.
    3. Rename `decrypted.mp4` → `merged.mp4` so the Merge stage (next in the
       pipeline) sees it and passes through without doing more work.

- `aes128` → in-process `cryptography` AES-128-CBC decrypt over TS segments.
  (Wired in M2.10.5 — stub for now.)

Dispatcher guard: any other `encryption_type` value here (e.g. DASH that
arrived with no encryption — theoretical) fails cleanly with
`error_code=dash_non_drm_not_implemented` per Plan Decision F.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from udemy_downloader.engine.mp4decrypt import (
    Mp4DecryptMissing,
    decrypt_fragmented_mp4,
)

log = logging.getLogger(__name__)


async def run_decrypt(ctx, download_id: int) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return
    enc = download.encryption_type
    if enc == "widevine":
        await _decrypt_widevine(ctx, download_id, download)
    elif enc == "aes128":
        await _decrypt_aes128(ctx, download_id, download)
    else:
        # Dispatcher guard (Plan Decision F): non-encrypted DASH or anything
        # else that ended up here is a bug, surface cleanly.
        await ctx.download_service.mark_failed(
            download_id,
            error_code="dash_non_drm_not_implemented",
            error_message=f"DECRYPTING with encryption_type={enc!r}",
        )


async def _decrypt_widevine(ctx, download_id: int, download) -> None:  # type: ignore[no-untyped-def]
    """β-shape: ffmpeg mux → mp4decrypt → emit merged.mp4."""
    if not ctx.mp4decrypt_path:
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="mp4decrypt_missing",
            error_message=(
                "mp4decrypt not on PATH; install Bento4 to decrypt Widevine. "
                "See `MP4DECRYPT_PATH` env var to override."
            ),
        )
        return

    kid_hex = download.encryption_kid
    if not kid_hex:
        await ctx.download_service.mark_failed(
            download_id,
            error_code="missing_kid",
            error_message="DECRYPTING reached without encryption_kid set",
        )
        return
    if ctx.keystore is None:
        await ctx.download_service.mark_failed(
            download_id,
            error_code="keystore_not_configured",
            error_message="KeystoreService not injected into PipelineContext",
        )
        return
    key_hex = ctx.keystore.lookup(kid_hex)
    if key_hex is None:
        # Should have been caught at Manifest; defensive double-check.
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="widevine_no_key",
            error_message=f"no key in keystore for KID {kid_hex} (re-checked at decrypt)",
        )
        return

    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)
    enc_video = temp_dir / "encrypted_video.mp4"
    enc_audio = temp_dir / "encrypted_audio.mp4"
    if not enc_video.exists():
        await ctx.download_service.mark_failed(
            download_id,
            error_code="missing_encrypted_video",
            error_message=f"{enc_video} not found",
        )
        return

    # FFmpeg #1: mux video + (optional) audio into a single multi-track CENC MP4.
    enc_av = temp_dir / "encrypted_av.mp4"
    cmd = [ctx.ffmpeg_path, "-y", "-i", str(enc_video)]
    if enc_audio.exists():
        cmd += ["-i", str(enc_audio)]
    cmd += ["-c", "copy", str(enc_av)]
    log.info("ffmpeg mux pre-decrypt: %s", " ".join(cmd))
    mux_proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await mux_proc.communicate()
    (temp_dir / "ffmpeg_mux.log").write_bytes(stderr or b"")
    if mux_proc.returncode != 0:
        await ctx.download_service.mark_failed(
            download_id,
            error_code="ffmpeg_mux_failed",
            error_message=f"ffmpeg pre-decrypt mux exit {mux_proc.returncode}",
        )
        return

    # mp4decrypt: produce decrypted multi-track MP4.
    merged = temp_dir / "merged.mp4"
    try:
        await decrypt_fragmented_mp4(
            mp4decrypt_path=ctx.mp4decrypt_path,
            keys={kid_hex: key_hex},
            input_path=enc_av,
            output_path=merged,
            log_path=temp_dir / "mp4decrypt.log",
        )
    except Mp4DecryptMissing:
        await ctx.download_service.mark_stream_only(
            download_id,
            error_code="mp4decrypt_missing",
            error_message="mp4decrypt invocation failed: missing tool",
        )
        return
    except Exception as exc:
        log.exception("mp4decrypt failed for %s", download_id)
        await ctx.download_service.mark_failed(
            download_id,
            error_code="decrypt_failed",
            error_message=str(exc),
        )
        return

    await ctx.download_service.transition(download_id, "decrypted")


async def _decrypt_aes128(ctx, download_id: int, download) -> None:  # type: ignore[no-untyped-def]
    """Plan M2.10.5: AES-128-CBC decrypt over TS segments in-process.

    Manifest stage wrote `aes128.key` (16 bytes) and optionally `aes128.iv`
    (hex) to temp dir. Each segment is decrypted independently; the IV for
    segment N is the explicit IV from EXT-X-KEY or — when absent — the
    segment sequence number (1-based) packed as 16-byte big-endian.

    Spec §11.5: PKCS7 padding is stripped from the LAST segment only.
    Intermediate segments are not padded.
    """
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)
    key_file = temp_dir / "aes128.key"
    if not key_file.exists():
        await ctx.download_service.mark_failed(
            download_id, error_code="aes128_no_key", error_message="aes128.key missing"
        )
        return
    key_bytes = key_file.read_bytes()
    iv_file = temp_dir / "aes128.iv"
    explicit_iv = bytes.fromhex(iv_file.read_text().strip()) if iv_file.exists() else None

    segments_dir = temp_dir / "segments"
    decrypted_dir = temp_dir / "decrypted_segments"
    decrypted_dir.mkdir(exist_ok=True)

    encrypted_segments = sorted(segments_dir.glob("*.ts"))
    last_idx = len(encrypted_segments) - 1
    for i, seg_path in enumerate(encrypted_segments):
        iv = explicit_iv if explicit_iv is not None else (i + 1).to_bytes(16, "big")
        encrypted = seg_path.read_bytes()
        cipher = Cipher(algorithms.AES(key_bytes), modes.CBC(iv))
        decryptor = cipher.decryptor()
        decrypted = decryptor.update(encrypted) + decryptor.finalize()
        # Strip PKCS7 padding from the last segment only (intermediates aren't padded).
        if i == last_idx:
            try:
                unpadder = padding.PKCS7(128).unpadder()
                decrypted = unpadder.update(decrypted) + unpadder.finalize()
            except ValueError:
                # Some encoders don't pad even the last segment; tolerate.
                pass
        (decrypted_dir / seg_path.name).write_bytes(decrypted)

    # Rewrite the local playlist to point at decrypted segments.
    playlist_text = (temp_dir / "playlist.m3u8").read_text()
    rewritten_lines: list[str] = []
    seg_idx = 0
    for line in playlist_text.splitlines():
        # Drop EXT-X-KEY so ffmpeg doesn't try to apply encryption again.
        if line.startswith("#EXT-X-KEY"):
            continue
        if not line.startswith("#") and line.strip() and seg_idx < len(encrypted_segments):
            rewritten_lines.append(
                (decrypted_dir / encrypted_segments[seg_idx].name).as_posix()
            )
            seg_idx += 1
        else:
            rewritten_lines.append(line)
    (temp_dir / "playlist.local.m3u8").write_text("\n".join(rewritten_lines))

    await ctx.download_service.transition(download_id, "decrypted")
