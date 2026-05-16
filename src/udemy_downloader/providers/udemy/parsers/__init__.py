"""Parsers v1 for the Udemy adapter."""

from udemy_downloader.providers.udemy.parsers.catalog_v1 import (
    parse_subscribed_courses_page,
    parse_subscription_enrollments_page,
)
from udemy_downloader.providers.udemy.parsers.drm_detect import (
    classify_lecture_asset,
    classify_master_playlist,
)
from udemy_downloader.providers.udemy.parsers.lecture_v1 import parse_lecture_detail
from udemy_downloader.providers.udemy.parsers.structure_v1 import (
    parse_curriculum_items_page,
)

__all__ = [
    "classify_lecture_asset",
    "classify_master_playlist",
    "parse_curriculum_items_page",
    "parse_lecture_detail",
    "parse_subscribed_courses_page",
    "parse_subscription_enrollments_page",
]
