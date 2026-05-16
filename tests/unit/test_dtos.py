"""DTOs are immutable, slot-based, hashable where it makes sense."""

from __future__ import annotations

import dataclasses

import pytest

from udemy_downloader.dtos import (
    CourseStructureDTO,
    CourseSummaryDTO,
    DrmStatus,
    LectureDetailDTO,
    LectureSummaryDTO,
    SectionDTO,
    SessionDTO,
    StreamKind,
    StreamVariantDTO,
)


def _course_summary() -> CourseSummaryDTO:
    return CourseSummaryDTO(
        provider_course_id="123",
        title="Test",
        instructor="Inst",
        thumbnail_url=None,
        duration_seconds=3600,
        lecture_count=10,
        completion_percentage=0.0,
        last_activity_at=None,
        slug="test",
        enrollment_kind="purchased",
    )


def test_course_summary_is_frozen() -> None:
    dto = _course_summary()
    with pytest.raises(dataclasses.FrozenInstanceError):
        dto.title = "Changed"  # type: ignore[misc]


def test_course_structure_default_empty() -> None:
    dto = CourseStructureDTO(provider_course_id="123")
    assert dto.sections == ()


def test_lecture_detail_default_empty_collections() -> None:
    dto = LectureDetailDTO(
        provider_lecture_id="L1",
        title="Intro",
        duration_seconds=120,
        drm_status=DrmStatus.CLEAR,
    )
    assert dto.variants == ()
    assert dto.subtitles == ()
    assert dto.resources == ()


def test_section_uses_tuple_for_lectures() -> None:
    section = SectionDTO(
        title="Sec 1",
        position=1,
        lectures=(
            LectureSummaryDTO(
                provider_lecture_id="L1",
                title="A",
                duration_seconds=60,
                position=1,
                content_type="video",
            ),
        ),
    )
    assert isinstance(section.lectures, tuple)


def test_stream_variant_kind_is_strenum() -> None:
    v = StreamVariantDTO(
        quality_label="1080p",
        height=1080,
        width=1920,
        kind=StreamKind.PROGRESSIVE_MP4,
        url="https://example.com/x.mp4",
    )
    assert v.kind == "progressive_mp4"
    assert v.kind is StreamKind.PROGRESSIVE_MP4


def test_session_dto_holds_token() -> None:
    s = SessionDTO(provider="udemy", access_token="abc")
    assert s.provider == "udemy"
    assert s.access_token == "abc"
