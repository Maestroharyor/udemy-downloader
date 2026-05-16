"""Segments stage — bounded concurrent fetch with retry.

Spec §11.2 + §11.5. Default 4 segments concurrently per lecture; retries per
the failure-handling matrix. Progress events are rate-limited at the bus
layer (500 ms). Crash-resume safe: writes via temp + os.replace.

Goes through services, not repos directly (plan correction #2).
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

import httpx

from udemy_downloader.dtos.events import DownloadProgressEvent
from udemy_downloader.events.topics import DOWNLOAD_PROGRESS

log = logging.getLogger(__name__)

_RETRY_TIMEOUT = 5
_RETRY_5XX = 3
_RETRY_BACKOFF_BASE = 0.5


async def _fetch_segment(
    client: httpx.AsyncClient,
    url: str,
    target: Path,
) -> int:
    if target.exists():  # noqa: ASYNC240
        existing = target.stat().st_size  # noqa: ASYNC240
        if existing > 0:
            return existing

    last_exc: Exception | None = None
    for attempt in range(_RETRY_TIMEOUT + 1):
        try:
            response = await client.get(url, timeout=httpx.Timeout(60))
            if response.status_code == 404:
                raise RuntimeError(f"segment 404: {url}")
            if response.status_code in (502, 503, 504):
                if attempt < _RETRY_5XX:
                    await asyncio.sleep(_RETRY_BACKOFF_BASE * (attempt + 1))
                    continue
                raise RuntimeError(f"segment {response.status_code}: {url}")
            response.raise_for_status()
            content = response.content

            content_length = response.headers.get("content-length")
            if content_length is not None and int(content_length) != len(content):
                raise RuntimeError(
                    f"segment size mismatch (got {len(content)}, "
                    f"expected {content_length}): {url}"
                )

            tmp_path = target.with_suffix(target.suffix + ".tmp")
            tmp_path.write_bytes(content)
            os.replace(tmp_path, target)
            return len(content)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_exc = exc
            if attempt < _RETRY_TIMEOUT:
                await asyncio.sleep(_RETRY_BACKOFF_BASE * (2**attempt))
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"segment fetch failed: {url}")


async def run_segments(ctx, download_id: int, *, concurrency: int = 4) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return

    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)

    # Plan M2.10.4: DASH/Widevine path — fetch video + audio segments and
    # concatenate to encrypted_video.mp4 / encrypted_audio.mp4 (Decrypt stage
    # then muxes + decrypts).
    if download.encryption_type == "widevine":
        await _fetch_dash_segments(ctx, download_id, temp_dir, concurrency=concurrency)
        await ctx.download_service.transition(download_id, "needs_decrypt")
        return

    if download.encryption_type == "clear" and not (temp_dir / "segments.txt").exists():
        await _fetch_progressive(ctx, download_id, temp_dir)
        await ctx.download_service.transition(download_id, "skip_decrypt")
        return

    # Plan M2.10.5: AES-128 HLS path — same segment download as clear HLS,
    # but transition to DECRYPTING instead of MERGING.
    if download.encryption_type == "aes128":
        await _fetch_hls_segments_inline(ctx, download_id, temp_dir, concurrency=concurrency)
        await ctx.download_service.transition(download_id, "needs_decrypt")
        return

    # Clear HLS path.
    await _fetch_hls_segments_inline(ctx, download_id, temp_dir, concurrency=concurrency)
    await ctx.download_service.transition(download_id, "skip_decrypt")


async def _fetch_hls_segments_inline(  # type: ignore[no-untyped-def]
    ctx, download_id: int, temp_dir: Path, *, concurrency: int = 4
) -> None:
    """Shared between clear HLS (transition skip_decrypt) and AES-128 HLS
    (transition needs_decrypt). Reads `segments.txt`, writes `.ts` files,
    rewrites the playlist to reference local files.
    """
    seg_file = temp_dir / "segments.txt"
    segment_urls = [s.strip() for s in seg_file.read_text().splitlines() if s.strip()]
    segments_dir = temp_dir / "segments"
    segments_dir.mkdir(exist_ok=True)

    semaphore = asyncio.Semaphore(concurrency)
    completed_count = 0
    total_bytes = 0

    async def _worker(
        idx: int, url: str,
        _sem: asyncio.Semaphore = semaphore,
        _dir: Path = segments_dir,
    ) -> None:
        nonlocal completed_count, total_bytes
        async with _sem:
            target = _dir / f"{idx:06d}.ts"
            n = await _fetch_segment(ctx.adapter._client, url, target)
            completed_count += 1
            total_bytes += n
            await ctx.download_service.set_progress(
                download_id,
                segments_completed=completed_count,
                bytes_downloaded=total_bytes,
            )
            ctx.event_bus.publish(
                DOWNLOAD_PROGRESS,
                DownloadProgressEvent(
                    download_id=download_id,
                    segments_completed=completed_count,
                    segments_total=len(segment_urls),
                    bytes_downloaded=total_bytes,
                ),
            )

    await asyncio.gather(*(_worker(i, u) for i, u in enumerate(segment_urls)))

    playlist_text = (temp_dir / "playlist.m3u8").read_text()
    rewritten_lines: list[str] = []
    seg_idx = 0
    for line in playlist_text.splitlines():
        if not line.startswith("#") and line.strip() and seg_idx < len(segment_urls):
            local = segments_dir / f"{seg_idx:06d}.ts"
            rewritten_lines.append(local.as_posix())
            seg_idx += 1
        else:
            rewritten_lines.append(line)
    (temp_dir / "playlist.local.m3u8").write_text("\n".join(rewritten_lines))


async def _fetch_dash_segments(  # type: ignore[no-untyped-def]
    ctx, download_id: int, temp_dir: Path, *, concurrency: int = 4
) -> None:
    """Plan M2.10.4: download DASH video + (optional) audio fragments,
    concatenate to `encrypted_video.mp4` and `encrypted_audio.mp4`.

    The Manifest stage already wrote the init segments to
    `video_init.m4s` / `audio_init.m4s` and the URL lists to
    `video_segments.txt` / `audio_segments.txt`.
    """
    for label in ("video", "audio"):
        init_file = temp_dir / f"{label}_init.m4s"
        list_file = temp_dir / f"{label}_segments.txt"
        if not init_file.exists() or not list_file.exists():
            if label == "audio":
                continue  # audio is optional
            await ctx.download_service.mark_failed(
                download_id,
                error_code=f"missing_{label}_init",
                error_message=f"{init_file} or {list_file} missing",
            )
            return

        segment_urls = [s.strip() for s in list_file.read_text().splitlines() if s.strip()]
        encrypted_path = temp_dir / f"encrypted_{label}.mp4"
        with encrypted_path.open("wb") as out:
            out.write(init_file.read_bytes())

        semaphore = asyncio.Semaphore(concurrency)
        completed_count = 0
        total_bytes = init_file.stat().st_size

        # Fetch sequentially writes are concurrent-unsafe; download to a per-
        # segment tmp dir, then append in order. Same retry/error path as HLS.
        segments_dir = temp_dir / f"{label}_segments"
        segments_dir.mkdir(exist_ok=True)

        async def _worker(
            idx: int, url: str,
            _sem: asyncio.Semaphore = semaphore,
            _dir: Path = segments_dir,
        ) -> int:
            async with _sem:
                target = _dir / f"{idx:06d}.m4s"
                return await _fetch_segment(ctx.adapter._client, url, target)

        sizes = await asyncio.gather(
            *(_worker(i, u) for i, u in enumerate(segment_urls))
        )
        with encrypted_path.open("ab") as out:
            for i in range(len(segment_urls)):
                seg = segments_dir / f"{i:06d}.m4s"
                out.write(seg.read_bytes())
                completed_count += 1
                total_bytes += sizes[i]

        await ctx.download_service.set_progress(
            download_id,
            segments_completed=completed_count,
            bytes_downloaded=total_bytes,
        )
        ctx.event_bus.publish(
            DOWNLOAD_PROGRESS,
            DownloadProgressEvent(
                download_id=download_id,
                segments_completed=completed_count,
                segments_total=len(segment_urls),
                bytes_downloaded=total_bytes,
            ),
        )


async def _fetch_progressive(ctx, download_id: int, temp_dir: Path) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return

    lecture_ctx = await ctx.course_service.get_lecture_context(download.lecture_id)
    if lecture_ctx is None:
        await ctx.download_service.mark_failed(
            download_id, error_code="lecture_missing", error_message="lecture gone"
        )
        return

    detail = await ctx.adapter.fetch_lecture_detail(
        ctx.session, lecture_ctx.provider_course_id, lecture_ctx.provider_lecture_id
    )
    if not detail.variants:
        await ctx.download_service.mark_failed(
            download_id, error_code="no_variants", error_message="no playable variants"
        )
        return
    variant = detail.variants[0]

    target = temp_dir / "video.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)

    response = await ctx.adapter._client.get(variant.url, timeout=httpx.Timeout(120))
    response.raise_for_status()
    target.write_bytes(response.content)

    await ctx.download_service.set_progress(
        download_id, segments_total=1, segments_completed=1, bytes_downloaded=len(response.content)
    )
