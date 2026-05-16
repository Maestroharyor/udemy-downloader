"""Resources stage — download supplementary assets next to the video."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import httpx

from udemy_downloader.engine.naming import sanitize

log = logging.getLogger(__name__)

_PARALLELISM = 2


async def run_resources(ctx, download_id: int, *, output_dir: Path, base_name: str) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return

    lecture_ctx = await ctx.course_service.get_lecture_context(download.lecture_id)
    if lecture_ctx is None:
        return

    detail = await ctx.adapter.fetch_lecture_detail(
        ctx.session, lecture_ctx.provider_course_id, lecture_ctx.provider_lecture_id
    )
    if not detail.resources:
        return

    output_dir.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240
    semaphore = asyncio.Semaphore(_PARALLELISM)

    async def _fetch_resource(asset_type: str, filename: str, url: str | None, body: str | None) -> None:
        async with semaphore:
            target = output_dir / f"{base_name} - {sanitize(filename)}"
            try:
                if asset_type == "article":
                    target = target.with_suffix(".html")
                    target.write_text(body or "")
                elif asset_type == "externallink":
                    target = target.with_suffix(".url")
                    target.write_text(f"[InternetShortcut]\nURL={url}\n")
                else:
                    if not url:
                        return
                    response = await ctx.adapter._client.get(url, timeout=httpx.Timeout(60))
                    response.raise_for_status()
                    target.write_bytes(response.content)
            except Exception:
                log.warning("resource fetch failed: %s (%s)", filename, url)

    await asyncio.gather(
        *(
            _fetch_resource(r.asset_type, r.filename, r.url, r.body_html)
            for r in detail.resources
        )
    )
