"""Catalog and structure DTOs.

Spec §6: provider-agnostic, immutable, stdlib-only. Adapters return these;
nothing higher up sees raw provider JSON.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class CourseSummaryDTO:
    """Returned by adapter.list_catalog()."""

    provider_course_id: str
    title: str
    instructor: str
    thumbnail_url: str | None
    duration_seconds: int | None
    lecture_count: int | None
    completion_percentage: float | None
    last_activity_at: datetime | None
    slug: str
    enrollment_kind: str  # "purchased" | "subscription"


@dataclass(frozen=True, slots=True)
class LectureSummaryDTO:
    """Per-lecture entry in CourseStructureDTO. No stream URLs yet."""

    provider_lecture_id: str
    title: str
    duration_seconds: int | None
    position: int
    content_type: str  # "video" | "quiz" | "article" | "coding"


@dataclass(frozen=True, slots=True)
class SectionDTO:
    title: str
    position: int
    lectures: tuple[LectureSummaryDTO, ...]


@dataclass(frozen=True, slots=True)
class CourseStructureDTO:
    provider_course_id: str
    sections: tuple[SectionDTO, ...] = field(default_factory=tuple)
