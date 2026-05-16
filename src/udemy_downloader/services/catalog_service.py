"""Catalog service — refresh + read."""

from __future__ import annotations

from udemy_downloader.db.engine import Database
from udemy_downloader.db.models import Course
from udemy_downloader.db.repositories import CourseRepo
from udemy_downloader.dtos import SessionDTO
from udemy_downloader.services.registry_service import ProviderRegistry


class CatalogService:
    def __init__(self, db: Database, registry: ProviderRegistry) -> None:
        self._db = db
        self._registry = registry

    async def refresh(self, session: SessionDTO) -> int:
        """Pull catalog from adapter and upsert. Returns count of upserted rows."""
        repo = CourseRepo(self._db)
        adapter = self._registry.adapter
        count = 0
        async for summary in adapter.list_catalog(session):
            await repo.upsert_summary(
                provider_id=self._registry.provider_id,
                provider_course_id=summary.provider_course_id,
                title=summary.title,
                slug=summary.slug,
                instructor=summary.instructor,
                thumbnail_url=summary.thumbnail_url,
                duration_seconds=summary.duration_seconds,
                lecture_count=summary.lecture_count,
                completion_percentage=summary.completion_percentage,
                last_activity_at=summary.last_activity_at,
                enrollment_kind=summary.enrollment_kind,
                adapter_version=adapter.adapter_version,
            )
            count += 1
        return count

    async def list_courses(self) -> list[Course]:
        return await CourseRepo(self._db).list_all(self._registry.provider_id)
