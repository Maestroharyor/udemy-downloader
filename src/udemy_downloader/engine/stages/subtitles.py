"""Subtitles stage — fetch caption tracks, convert WebVTT to SRT sidecar.

Failures here do not fail the whole lecture (spec §11.5 risk #6); we emit a
warning and proceed without the subtitle.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx

log = logging.getLogger(__name__)


def vtt_to_srt(vtt_text: str) -> str:
    """Convert a basic WebVTT body to SRT.

    Handles the common case: `WEBVTT` header, optional cue identifiers, then
    timestamps with `.` decimal separators (SRT uses `,`).
    """
    lines = vtt_text.splitlines()
    # Strip the WEBVTT header block (header line + any lines until first blank)
    if lines and lines[0].startswith("WEBVTT"):
        i = 1
        while i < len(lines) and lines[i].strip():
            i += 1
        lines = lines[i:]
    text = "\n".join(lines)
    # Convert `.` in timestamps to `,`: HH:MM:SS.mmm → HH:MM:SS,mmm
    text = re.sub(
        r"(\d{2}:\d{2}:\d{2})\.(\d{3})", r"\1,\2", text
    )
    # Number cues sequentially.
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    out_blocks: list[str] = []
    counter = 1
    for block in blocks:
        # If first line is already a numeric cue id, replace; otherwise prepend.
        block_lines = block.splitlines()
        if block_lines and block_lines[0].strip().isdigit():
            block_lines = block_lines[1:]
        out_blocks.append(f"{counter}\n" + "\n".join(block_lines))
        counter += 1
    return "\n\n".join(out_blocks) + "\n"


async def run_subtitles(ctx, download_id: int, *, output_dir: Path, base_name: str) -> None:  # type: ignore[no-untyped-def]
    """Fetch and write subtitle sidecars. Best-effort."""
    download = await ctx.download_service.get(download_id)
    if download is None:
        return

    from sqlalchemy import select

    from udemy_downloader.db.models import Course, Lecture, Section

    async with ctx.db.session_scope() as session:
        result = await session.execute(
            select(Lecture, Course)
            .join(Section, Lecture.section_id == Section.id)
            .join(Course, Section.course_id == Course.id)
            .where(Lecture.id == download.lecture_id)
        )
        row = result.one()
        lecture, course = row

    detail = await ctx.adapter.fetch_lecture_detail(
        ctx.session, course.provider_course_id, lecture.provider_lecture_id
    )

    output_dir.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240
    for track in detail.subtitles:
        try:
            response = await ctx.adapter._client.get(track.url, timeout=httpx.Timeout(30))
            response.raise_for_status()
            text = response.text
            srt_text = vtt_to_srt(text) if track.fmt == "vtt" else text
            target = output_dir / f"{base_name}.{track.language_code}.srt"
            target.write_text(srt_text)
        except Exception:
            log.warning("subtitle fetch failed for %s (%s)", track.language_code, track.url)
            continue
