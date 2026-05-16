"""Course / Section / Lecture repository."""

from __future__ import annotations

import json
from datetime import datetime
from typing import NotRequired, TypedDict

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Course, Lecture, Section


class LectureInput(TypedDict):
    provider_lecture_id: str
    title: str
    position: int
    duration_seconds: NotRequired[int | None]
    content_type: NotRequired[str]


class SectionInput(TypedDict):
    title: str
    position: int
    lectures: list[LectureInput]


class CourseRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert_summary(
        self,
        *,
        provider_id: int,
        provider_course_id: str,
        title: str,
        slug: str,
        instructor: str | None,
        thumbnail_url: str | None,
        duration_seconds: int | None,
        lecture_count: int | None,
        completion_percentage: float | None,
        last_activity_at: datetime | None,
        enrollment_kind: str,
        adapter_version: str,
        metadata: dict[str, object] | None = None,
    ) -> Course:
        async with self._db.write_scope() as session:
            existing = await session.scalar(
                select(Course).where(
                    Course.provider_id == provider_id,
                    Course.provider_course_id == provider_course_id,
                )
            )
            if existing is None:
                course = Course(
                    provider_id=provider_id,
                    provider_course_id=provider_course_id,
                    title=title,
                    slug=slug,
                    instructor=instructor,
                    thumbnail_url=thumbnail_url,
                    duration_seconds=duration_seconds,
                    lecture_count=lecture_count,
                    completion_percentage=completion_percentage,
                    last_activity_at=last_activity_at,
                    enrollment_kind=enrollment_kind,
                    adapter_version_at_fetch=adapter_version,
                    metadata_json=json.dumps(metadata or {}, sort_keys=True),
                )
                session.add(course)
                await session.flush()
                return course
            existing.title = title
            existing.slug = slug
            existing.instructor = instructor
            existing.thumbnail_url = thumbnail_url
            existing.duration_seconds = duration_seconds
            existing.lecture_count = lecture_count
            existing.completion_percentage = completion_percentage
            existing.last_activity_at = last_activity_at
            existing.enrollment_kind = enrollment_kind
            existing.adapter_version_at_fetch = adapter_version
            existing.metadata_json = json.dumps(metadata or {}, sort_keys=True)
            return existing

    async def list_all(self, provider_id: int) -> list[Course]:
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Course)
                .where(Course.provider_id == provider_id)
                .order_by(Course.last_activity_at.desc().nulls_last(), Course.title)
            )
            return list(result.scalars().all())

    async def get(self, course_id: int) -> Course | None:
        async with self._db.session_scope() as session:
            return await session.get(Course, course_id)

    async def get_with_structure(self, course_id: int) -> Course | None:
        """Eager-load sections + lectures for the detail page."""
        async with self._db.session_scope() as session:
            result = await session.execute(
                select(Course)
                .where(Course.id == course_id)
                .options(selectinload(Course.sections).selectinload(Section.lectures))
            )
            return result.scalar_one_or_none()

    async def replace_structure(
        self,
        course_id: int,
        sections: list[SectionInput],
    ) -> None:
        """Replace the section/lecture tree for this course in one transaction.

        Delete-and-re-add rather than diff — courses are small and parser drift
        could leave stale rows otherwise.
        """
        async with self._db.write_scope() as session:
            existing = (
                await session.execute(select(Section).where(Section.course_id == course_id))
            ).scalars().all()
            for section in existing:
                await session.delete(section)
            await session.flush()

            for section_input in sections:
                section = Section(
                    course_id=course_id,
                    title=section_input["title"],
                    position=section_input["position"],
                )
                session.add(section)
                await session.flush()
                for lecture_input in section_input["lectures"]:
                    lecture = Lecture(
                        section_id=section.id,
                        provider_lecture_id=lecture_input["provider_lecture_id"],
                        title=lecture_input["title"],
                        duration_seconds=lecture_input.get("duration_seconds"),
                        position=lecture_input["position"],
                        content_type=lecture_input.get("content_type", "video"),
                    )
                    session.add(lecture)


class LectureRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, lecture_id: int) -> Lecture | None:
        async with self._db.session_scope() as session:
            return await session.get(Lecture, lecture_id)

    async def update_drm(
        self, lecture_id: int, *, stream_type: str | None, drm_status: str | None
    ) -> None:
        async with self._db.write_scope() as session:
            row = await session.get(Lecture, lecture_id)
            if row is None:
                return
            row.stream_type = stream_type
            row.drm_status = drm_status
