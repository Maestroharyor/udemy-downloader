"""Structure v1 parser.

Walks the discriminator-driven `_class` flat list from `cached-subscriber-
curriculum-items` and assembles a CourseStructureDTO.
"""

from __future__ import annotations

from typing import Any

from udemy_downloader.dtos import CourseStructureDTO, LectureSummaryDTO, SectionDTO

_DEFAULT_SECTION_TITLE = "Course content"


def _content_type_for(item: dict[str, Any]) -> str:
    cls = str(item.get("_class", "lecture")).lower()
    if cls == "quiz":
        return "quiz"
    if cls == "practice":
        return "coding"
    asset_type = str((item.get("asset") or {}).get("asset_type", "")).lower()
    if asset_type == "article":
        return "article"
    return "video"


def parse_curriculum_items_page(
    page: dict[str, Any],
    *,
    provider_course_id: str,
) -> CourseStructureDTO:
    """Single-page parser. The adapter calls this for each page if the response
    is paginated and stitches sections together."""
    sections: list[SectionDTO] = []
    current_lectures: list[LectureSummaryDTO] = []
    current_title = _DEFAULT_SECTION_TITLE
    current_position = 1
    next_section_position = 1

    for item in page.get("results", []):
        cls = str(item.get("_class", "")).lower()
        if cls == "chapter":
            # Flush previous section if it has lectures
            if current_lectures or sections:
                sections.append(
                    SectionDTO(
                        title=current_title,
                        position=current_position,
                        lectures=tuple(current_lectures),
                    )
                )
            current_lectures = []
            current_title = str(item.get("title", _DEFAULT_SECTION_TITLE))
            current_position = int(item.get("object_index") or next_section_position)
            next_section_position = current_position + 1
        elif cls in ("lecture", "quiz", "practice"):
            duration = (item.get("asset") or {}).get("length") if cls == "lecture" else None
            current_lectures.append(
                LectureSummaryDTO(
                    provider_lecture_id=str(item["id"]),
                    title=str(item.get("title", "")),
                    duration_seconds=duration,
                    position=int(item.get("object_index") or len(current_lectures) + 1),
                    content_type=_content_type_for(item),
                )
            )
        else:
            continue  # skip unknown discriminators

    # Flush the last section.
    if current_lectures or sections:
        sections.append(
            SectionDTO(
                title=current_title,
                position=current_position,
                lectures=tuple(current_lectures),
            )
        )

    return CourseStructureDTO(
        provider_course_id=provider_course_id,
        sections=tuple(sections),
    )
