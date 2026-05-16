"""Parsers v1 for the two catalog endpoints.

Versioned per spec §16.3: when Udemy changes shape, add `_v2.py` next to v1
rather than editing in place. Old cassettes keep exercising v1; new ones
exercise v2.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from typing import Any

from udemy_downloader.dtos import CourseSummaryDTO


def _slug_from_url(url: str | None, fallback: str) -> str:
    """`/course/some-slug/` → `some-slug`. Falls back to `fallback` if URL absent."""
    if not url:
        return fallback
    parts = [p for p in url.strip("/").split("/") if p]
    if not parts:
        return fallback
    return parts[-1]


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    # Udemy returns ISO-8601 with Z. Python's fromisoformat handles offsets.
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _parse_instructor(course: dict[str, Any]) -> str:
    instructors = course.get("visible_instructors") or []
    if not instructors:
        return ""
    return str(instructors[0].get("display_name", ""))


def _parse_summary(course: dict[str, Any], *, enrollment_kind: str) -> CourseSummaryDTO:
    course_id = str(course["id"])
    return CourseSummaryDTO(
        provider_course_id=course_id,
        title=str(course.get("title", "")),
        instructor=_parse_instructor(course),
        thumbnail_url=course.get("image_480x270") or course.get("image_240x135"),
        duration_seconds=None,  # not in catalog payload; structure stage fills detail
        lecture_count=course.get("num_lectures"),
        completion_percentage=course.get("completion_ratio"),
        last_activity_at=_parse_iso(course.get("last_accessed_time")),
        slug=_slug_from_url(course.get("url"), course_id),
        enrollment_kind=enrollment_kind,
    )


def parse_subscribed_courses_page(
    page: dict[str, Any],
) -> Iterator[CourseSummaryDTO]:
    """`/api-2.0/users/me/subscribed-courses/` — purchased courses (and some
    Personal Plan rows; we tag everything from this endpoint as `purchased`
    and let the subscription endpoint reclassify any duplicate via dedup-merge).
    """
    for course in page.get("results", []):
        yield _parse_summary(course, enrollment_kind="purchased")


def parse_subscription_enrollments_page(
    page: dict[str, Any],
) -> Iterator[CourseSummaryDTO]:
    """`/api-2.0/users/me/subscription-course-enrollments/` — Personal Plan only.

    The shape wraps each row as `{"course": {...}}`.
    """
    for row in page.get("results", []):
        course = row.get("course") or row  # tolerate either shape
        yield _parse_summary(course, enrollment_kind="subscription")
