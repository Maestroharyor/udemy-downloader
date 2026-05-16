"""Structure v1 parser — `cached-subscriber-curriculum-items` discriminator-driven."""

from __future__ import annotations

from udemy_downloader.providers.udemy.parsers.structure_v1 import (
    parse_curriculum_items_page,
)


def test_chapters_become_sections_with_lecture_children() -> None:
    page = {
        "results": [
            {"_class": "chapter", "id": 1, "title": "Section 1", "object_index": 1},
            {
                "_class": "lecture",
                "id": 11,
                "title": "Intro",
                "object_index": 1,
                "asset": {"asset_type": "Video", "length": 120},
            },
            {
                "_class": "lecture",
                "id": 12,
                "title": "Setup",
                "object_index": 2,
                "asset": {"asset_type": "Video", "length": 240},
            },
            {"_class": "chapter", "id": 2, "title": "Section 2", "object_index": 2},
            {
                "_class": "lecture",
                "id": 21,
                "title": "Deep dive",
                "object_index": 1,
                "asset": {"asset_type": "Video", "length": 600},
            },
            # quizzes/practice tests are present but represented with their own type
            {
                "_class": "quiz",
                "id": 31,
                "title": "Knowledge check",
                "object_index": 2,
            },
        ]
    }
    structure = parse_curriculum_items_page(page, provider_course_id="100")
    assert structure.provider_course_id == "100"
    assert len(structure.sections) == 2
    s1, s2 = structure.sections
    assert s1.title == "Section 1"
    assert [lec.title for lec in s1.lectures] == ["Intro", "Setup"]
    assert [lec.duration_seconds for lec in s1.lectures] == [120, 240]
    assert [lec.content_type for lec in s1.lectures] == ["video", "video"]
    assert [lec.title for lec in s2.lectures] == ["Deep dive", "Knowledge check"]
    assert s2.lectures[1].content_type == "quiz"


def test_orphan_lectures_before_first_chapter_get_default_section() -> None:
    page = {
        "results": [
            {
                "_class": "lecture",
                "id": 11,
                "title": "Lonely",
                "object_index": 1,
                "asset": {"asset_type": "Video", "length": 60},
            },
            {"_class": "chapter", "id": 2, "title": "Real section", "object_index": 1},
            {
                "_class": "lecture",
                "id": 21,
                "title": "In section",
                "object_index": 1,
                "asset": {"asset_type": "Video", "length": 60},
            },
        ]
    }
    structure = parse_curriculum_items_page(page, provider_course_id="200")
    assert len(structure.sections) == 2
    assert structure.sections[0].title  # synthetic section title
    assert [lec.title for lec in structure.sections[0].lectures] == ["Lonely"]
    assert [lec.title for lec in structure.sections[1].lectures] == ["In section"]


def test_empty_results_returns_no_sections() -> None:
    structure = parse_curriculum_items_page({"results": []}, provider_course_id="X")
    assert structure.sections == ()


def test_lecture_position_preserved_from_object_index() -> None:
    page = {
        "results": [
            {"_class": "chapter", "id": 1, "title": "S", "object_index": 1},
            {
                "_class": "lecture",
                "id": 11,
                "title": "A",
                "object_index": 7,
                "asset": {"asset_type": "Video", "length": 30},
            },
        ]
    }
    structure = parse_curriculum_items_page(page, provider_course_id="X")
    assert structure.sections[0].lectures[0].position == 7
