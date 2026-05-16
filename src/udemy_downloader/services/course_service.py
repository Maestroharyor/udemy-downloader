"""Course service — structure refresh + read.

Also exposes lecture-context helpers used by engine stages so the engine
never queries repositories directly (spec §5, plan correction #2).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Course, Lecture, Section
from udemy_downloader.db.repositories import (
    CourseRepo,
    LectureInput,
    LectureRepo,
    SectionInput,
)
from udemy_downloader.dtos import SessionDTO
from udemy_downloader.services.registry_service import ProviderRegistry


@dataclass(frozen=True)
class LectureContext:
    """Read-only snapshot of a lecture's section + course context.

    Used by pipeline stages to look up provider IDs without querying repos
    directly. Plain dataclass — not an ORM row, no lazy-loading surprises.
    """

    lecture_id: int
    lecture_title: str
    lecture_position: int
    provider_lecture_id: str
    section_id: int
    section_position: int
    section_title: str
    course_id: int
    course_slug: str
    provider_course_id: str


class CourseService:
    def __init__(self, db: Database, registry: ProviderRegistry) -> None:
        self._db = db
        self._registry = registry

    async def refresh_structure(self, session: SessionDTO, course_id: int) -> None:
        repo = CourseRepo(self._db)
        course = await repo.get(course_id)
        if course is None:
            return
        structure = await self._registry.adapter.fetch_structure(
            session, course.provider_course_id
        )
        sections: list[SectionInput] = []
        for section in structure.sections:
            lectures: list[LectureInput] = [
                {
                    "provider_lecture_id": lec.provider_lecture_id,
                    "title": lec.title,
                    "duration_seconds": lec.duration_seconds,
                    "position": lec.position,
                    "content_type": lec.content_type,
                }
                for lec in section.lectures
            ]
            sections.append(
                {"title": section.title, "position": section.position, "lectures": lectures}
            )
        await repo.replace_structure(course_id, sections)

    async def get_with_structure(self, course_id: int) -> Course | None:
        return await CourseRepo(self._db).get_with_structure(course_id)

    async def get_lecture_context(self, lecture_id: int) -> LectureContext | None:
        """Return the lecture's section/course context as a frozen DTO.
        Engine stages use this instead of writing SQL.
        """
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Lecture, Section, Course)
                .join(Section, Lecture.section_id == Section.id)
                .join(Course, Section.course_id == Course.id)
                .where(Lecture.id == lecture_id)
            )
            row = result.first()
            if row is None:
                return None
            lecture, section, course = row
            return LectureContext(
                lecture_id=lecture.id,
                lecture_title=lecture.title,
                lecture_position=lecture.position,
                provider_lecture_id=lecture.provider_lecture_id,
                section_id=section.id,
                section_position=section.position,
                section_title=section.title,
                course_id=course.id,
                course_slug=course.slug,
                provider_course_id=course.provider_course_id,
            )

    async def update_lecture_drm(
        self, lecture_id: int, *, stream_type: str | None, drm_status: str | None
    ) -> None:
        """Set the DRM/stream-type columns on a lecture. Used by Analysis +
        Manifest stages to drive the UI badge.
        """
        await LectureRepo(self._db).update_drm(
            lecture_id, stream_type=stream_type, drm_status=drm_status
        )
