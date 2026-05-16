"""Lecture detail v1 parser — turns the giant asset+supplementary_assets blob
into a LectureDetailDTO with classified DRM, stream variants, subtitles, and
resources.
"""

from __future__ import annotations

from udemy_downloader.dtos import DrmStatus, StreamKind
from udemy_downloader.providers.udemy.parsers.lecture_v1 import parse_lecture_detail


def _wrap(lecture: dict[str, object]) -> dict[str, object]:
    """Lecture detail responses wrap the lecture body at top level."""
    return lecture


def test_progressive_mp4_lecture_yields_clear_status() -> None:
    payload = _wrap(
        {
            "id": 12345,
            "title": "Intro",
            "asset": {
                "asset_type": "Video",
                "length": 300,
                "course_is_drmed": False,
                "media_sources": [],
                "stream_urls": {
                    "Video": [
                        {
                            "type": "video/mp4",
                            "label": "1080",
                            "file": "https://cdn/v/1080.mp4",
                        },
                        {
                            "type": "video/mp4",
                            "label": "720",
                            "file": "https://cdn/v/720.mp4",
                        },
                    ]
                },
                "captions": [],
            },
            "supplementary_assets": [],
        }
    )
    dto = parse_lecture_detail(payload)
    assert dto.provider_lecture_id == "12345"
    assert dto.title == "Intro"
    assert dto.duration_seconds == 300
    assert dto.drm_status == DrmStatus.CLEAR
    qualities = [v.quality_label for v in dto.variants]
    assert "1080" in qualities and "720" in qualities
    assert dto.variants[0].kind == StreamKind.PROGRESSIVE_MP4


def test_widevine_lecture_yields_widevine_status_and_no_variants() -> None:
    payload = _wrap(
        {
            "id": 999,
            "title": "DRM",
            "asset": {
                "asset_type": "Video",
                "course_is_drmed": True,
                "media_license_token": "abc",
                "media_sources": [
                    {"type": "application/dash+xml", "src": "https://cdn/v.mpd"}
                ],
                "stream_urls": {"Video": []},
                "captions": [],
            },
        }
    )
    dto = parse_lecture_detail(payload)
    assert dto.drm_status == DrmStatus.WIDEVINE
    # Plan M2.10 Decision #6: Widevine lectures now emit DASH variants so the
    # Manifest stage has a URL to follow. Whether we can decrypt is decided
    # after MPD parse + keystore lookup.
    assert len(dto.variants) == 1
    assert dto.variants[0].kind == StreamKind.DASH
    assert dto.variants[0].url == "https://cdn/v.mpd"


def test_hls_lecture_yields_pending_manifest() -> None:
    payload = _wrap(
        {
            "id": 1,
            "title": "HLS",
            "asset": {
                "asset_type": "Video",
                "course_is_drmed": False,
                "media_sources": [
                    {"type": "application/x-mpegURL", "src": "https://cdn/master.m3u8"}
                ],
                "stream_urls": {"Video": []},
            },
        }
    )
    dto = parse_lecture_detail(payload)
    assert dto.drm_status == DrmStatus.AES128_PENDING_MANIFEST
    assert len(dto.variants) >= 1
    assert dto.variants[0].kind == StreamKind.HLS


def test_captions_become_subtitle_tracks() -> None:
    payload = _wrap(
        {
            "id": 1,
            "title": "x",
            "asset": {
                "asset_type": "Video",
                "course_is_drmed": False,
                "stream_urls": {
                    "Video": [{"type": "video/mp4", "label": "720", "file": "https://x.mp4"}]
                },
                "captions": [
                    {
                        "id": 1,
                        "title": "English",
                        "video_label": "English",
                        "locale_id": "en_US",
                        "url": "https://cdn/sub/en.vtt",
                        "auto_generated": False,
                    },
                    {
                        "id": 2,
                        "title": "Español",
                        "video_label": "Spanish",
                        "locale_id": "es_ES",
                        "url": "https://cdn/sub/es.vtt",
                        "auto_generated": True,
                    },
                ],
            },
        }
    )
    dto = parse_lecture_detail(payload)
    langs = [s.language_code for s in dto.subtitles]
    assert langs == ["en", "es"]
    assert dto.subtitles[1].is_auto_generated is True


def test_supplementary_assets_become_resources() -> None:
    payload = _wrap(
        {
            "id": 1,
            "title": "x",
            "asset": {
                "asset_type": "Video",
                "course_is_drmed": False,
                "stream_urls": {
                    "Video": [{"type": "video/mp4", "label": "720", "file": "https://x.mp4"}]
                },
            },
            "supplementary_assets": [
                {
                    "id": 100,
                    "asset_type": "File",
                    "filename": "slides.pdf",
                    "download_urls": {
                        "File": [{"file": "https://cdn/files/slides.pdf"}]
                    },
                },
                {
                    "id": 101,
                    "asset_type": "ExternalLink",
                    "filename": "Reference",
                    "external_url": "https://docs.example.com/x",
                },
                {
                    "id": 102,
                    "asset_type": "Article",
                    "filename": "intro.html",
                    "body": "<p>Welcome</p>",
                },
            ],
        }
    )
    dto = parse_lecture_detail(payload)
    types = [r.asset_type for r in dto.resources]
    assert "file" in types
    assert "externallink" in types
    assert "article" in types
    file_resource = next(r for r in dto.resources if r.asset_type == "file")
    assert file_resource.url == "https://cdn/files/slides.pdf"
    article = next(r for r in dto.resources if r.asset_type == "article")
    assert article.body_html == "<p>Welcome</p>"


def test_no_stream_lecture_yields_no_stream_status() -> None:
    payload = _wrap(
        {
            "id": 1,
            "title": "Quiz-only",
            "asset": {
                "asset_type": "Quiz",
                "course_is_drmed": False,
                "media_sources": [],
                "stream_urls": {"Video": []},
            },
        }
    )
    dto = parse_lecture_detail(payload)
    assert dto.drm_status == DrmStatus.NO_STREAM
