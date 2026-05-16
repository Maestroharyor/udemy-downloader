"""Catalog v1 parsers — both the subscribed-courses and subscription
enrollments shapes. Spec §9 + plan correction merging both endpoints.
"""

from __future__ import annotations

from udemy_downloader.providers.udemy.parsers.catalog_v1 import (
    parse_subscribed_courses_page,
    parse_subscription_enrollments_page,
)


def test_subscribed_courses_page_yields_summaries() -> None:
    page = {
        "count": 2,
        "next": None,
        "results": [
            {
                "id": 12345,
                "title": "Bought Course",
                "url": "/course/bought-course/",
                "headline": "Buy this thing",
                "image_240x135": "https://img/240.jpg",
                "image_480x270": "https://img/480.jpg",
                "completion_ratio": 0.42,
                "last_accessed_time": "2026-04-01T10:00:00Z",
                "num_lectures": 50,
                "content_info": "5 hours",
                "visible_instructors": [{"display_name": "Jane Doe"}],
            },
            {
                "id": 67890,
                "title": "Other Course",
                "url": "/course/other-course/",
                "image_240x135": None,
                "image_480x270": None,
                "completion_ratio": 0.0,
                "last_accessed_time": None,
                "num_lectures": 12,
                "visible_instructors": [],
            },
        ],
    }
    summaries = list(parse_subscribed_courses_page(page))
    assert len(summaries) == 2
    first = summaries[0]
    assert first.provider_course_id == "12345"
    assert first.title == "Bought Course"
    assert first.instructor == "Jane Doe"
    assert first.thumbnail_url == "https://img/480.jpg"
    assert first.lecture_count == 50
    assert first.completion_percentage == 0.42
    assert first.enrollment_kind == "purchased"
    assert first.slug == "bought-course"
    assert first.last_activity_at is not None
    assert first.last_activity_at.year == 2026

    second = summaries[1]
    assert second.thumbnail_url is None
    assert second.last_activity_at is None
    assert second.instructor == ""  # no instructors in payload


def test_subscription_enrollments_page_marks_enrollment_kind() -> None:
    page = {
        "count": 1,
        "next": None,
        "results": [
            {
                "course": {
                    "id": 99999,
                    "title": "Personal Plan Course",
                    "url": "/course/personal-plan-course/",
                    "image_240x135": "https://img/p240.jpg",
                    "image_480x270": "https://img/p480.jpg",
                    "completion_ratio": 0.10,
                    "headline": "subscription",
                    "num_lectures": 30,
                    "visible_instructors": [{"display_name": "Sub Instructor"}],
                }
            }
        ],
    }
    summaries = list(parse_subscription_enrollments_page(page))
    assert len(summaries) == 1
    s = summaries[0]
    assert s.provider_course_id == "99999"
    assert s.enrollment_kind == "subscription"
    assert s.title == "Personal Plan Course"
    assert s.instructor == "Sub Instructor"


def test_empty_page_yields_no_results() -> None:
    page: dict[str, object] = {"count": 0, "next": None, "results": []}
    assert list(parse_subscribed_courses_page(page)) == []
    assert list(parse_subscription_enrollments_page(page)) == []


def test_slug_falls_back_to_id_when_url_missing() -> None:
    page: dict[str, object] = {"results": [{"id": 555, "title": "X", "url": None}]}
    summaries = list(parse_subscribed_courses_page(page))
    assert summaries[0].slug == "555"
