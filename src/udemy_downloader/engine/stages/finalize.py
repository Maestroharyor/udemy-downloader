"""Finalize stage — atomic move temp video to permanent path, update ledger,
publish completion event, clean up temp dir.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

from udemy_downloader.dtos.events import DownloadCompletedEvent
from udemy_downloader.engine.naming import lecture_filename, section_dirname
from udemy_downloader.engine.stages.resources import run_resources
from udemy_downloader.engine.stages.subtitles import run_subtitles
from udemy_downloader.events.topics import DOWNLOAD_COMPLETED

log = logging.getLogger(__name__)


async def run_finalize(ctx, download_id: int) -> None:  # type: ignore[no-untyped-def]
    download = await ctx.download_service.get(download_id)
    if download is None:
        return
    temp_dir = Path(ctx.storage_root) / "temp" / str(download_id)
    merged = temp_dir / "merged.mp4"
    if not merged.exists():
        await ctx.download_service.mark_failed(
            download_id, error_code="merge_missing", error_message="no merged.mp4"
        )
        return

    from sqlalchemy import select

    from udemy_downloader.db.models import Course, Lecture, Section

    async with ctx.db.session_scope() as session:
        result = await session.execute(
            select(Lecture, Section, Course)
            .join(Section, Lecture.section_id == Section.id)
            .join(Course, Section.course_id == Course.id)
            .where(Lecture.id == download.lecture_id)
        )
        lecture, section, course = result.one()

    course_dir = (
        Path(ctx.storage_root)
        / "courses"
        / "udemy"
        / course.slug
    )
    videos_dir = course_dir / "videos" / section_dirname(section.position, section.title)
    subtitles_dir = course_dir / "subtitles" / section_dirname(section.position, section.title)
    resources_dir = course_dir / "resources" / section_dirname(section.position, section.title)

    videos_dir.mkdir(parents=True, exist_ok=True)

    base_name = lecture_filename(
        section_position=section.position,
        lecture_position=lecture.position,
        title=lecture.title,
    )
    final_video_path = videos_dir / f"{base_name}.mp4"
    # Atomic move; fall back to copy+remove across filesystems.
    try:
        os.replace(merged, final_video_path)
    except OSError:
        shutil.copy2(merged, final_video_path)
        merged.unlink(missing_ok=True)

    # Subtitles + resources sidecars.
    await run_subtitles(ctx, download_id, output_dir=subtitles_dir, base_name=base_name)
    await run_resources(ctx, download_id, output_dir=resources_dir, base_name=base_name)

    await ctx.download_service.mark_completed(download_id, file_path=str(final_video_path))

    # Clean up the temp dir.
    shutil.rmtree(temp_dir, ignore_errors=True)

    ctx.event_bus.publish(
        DOWNLOAD_COMPLETED,
        DownloadCompletedEvent(
            download_id=download_id,
            lecture_id=lecture.id,
            file_path=str(final_video_path),
        ),
    )
