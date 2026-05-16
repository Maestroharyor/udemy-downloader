"""Lecture detail v1 parser — the giant `asset + supplementary_assets` blob
becomes a LectureDetailDTO with classified DRM and typed sub-objects.
"""

from __future__ import annotations

from typing import Any

from udemy_downloader.dtos import (
    DrmStatus,
    LectureDetailDTO,
    ResourceDTO,
    StreamKind,
    StreamVariantDTO,
    SubtitleTrackDTO,
)
from udemy_downloader.providers.udemy.parsers.drm_detect import classify_lecture_asset


def _parse_progressive_variants(asset: dict[str, Any]) -> list[StreamVariantDTO]:
    variants: list[StreamVariantDTO] = []
    stream_urls = (asset.get("stream_urls") or {}).get("Video") or []
    for entry in stream_urls:
        type_ = str(entry.get("type", "")).lower()
        if type_ not in {"video/mp4", "mp4"}:
            continue
        label = str(entry.get("label") or "auto")
        try:
            height: int | None = int(label) if label.isdigit() else None
        except ValueError:
            height = None
        variants.append(
            StreamVariantDTO(
                quality_label=label,
                height=height,
                width=None,
                kind=StreamKind.PROGRESSIVE_MP4,
                url=str(entry.get("file", "")),
            )
        )
    return variants


def _parse_hls_variants(asset: dict[str, Any]) -> list[StreamVariantDTO]:
    variants: list[StreamVariantDTO] = []
    # HLS variants come from `media_sources` (preferred) or `stream_urls.Video[*].file`
    # ending in .m3u8.
    for ms in asset.get("media_sources") or []:
        ms_type = str(ms.get("type", "")).lower()
        ms_src = str(ms.get("src", ""))
        if "mpegurl" in ms_type or ms_src.endswith(".m3u8"):
            variants.append(
                StreamVariantDTO(
                    quality_label="auto",
                    height=None,
                    width=None,
                    kind=StreamKind.HLS,
                    url=ms_src,
                )
            )
    if variants:
        return variants
    # Fall back to scanning stream_urls.Video for m3u8 entries.
    for entry in (asset.get("stream_urls") or {}).get("Video") or []:
        url = str(entry.get("file", ""))
        if url.endswith(".m3u8"):
            variants.append(
                StreamVariantDTO(
                    quality_label="auto",
                    height=None,
                    width=None,
                    kind=StreamKind.HLS,
                    url=url,
                )
            )
    return variants


def _parse_subtitles(asset: dict[str, Any]) -> list[SubtitleTrackDTO]:
    tracks: list[SubtitleTrackDTO] = []
    for caption in asset.get("captions") or []:
        url = str(caption.get("url", ""))
        if not url:
            continue
        locale = str(caption.get("locale_id", ""))
        lang = locale.split("_", 1)[0] if locale else ""
        if not lang:
            lang = str(caption.get("video_label", ""))[:5].lower()
        fmt = "vtt" if url.endswith(".vtt") else "srt"
        tracks.append(
            SubtitleTrackDTO(
                language_code=lang,
                label=str(caption.get("video_label") or caption.get("title", lang)),
                url=url,
                is_auto_generated=bool(caption.get("auto_generated", False)),
                fmt=fmt,
            )
        )
    return tracks


def _parse_resources(payload: dict[str, Any]) -> list[ResourceDTO]:
    resources: list[ResourceDTO] = []
    for entry in payload.get("supplementary_assets") or []:
        asset_type = str(entry.get("asset_type", "")).lower().replace("-", "")
        rid = str(entry.get("id", ""))
        filename = str(entry.get("filename") or entry.get("title") or rid)

        if asset_type == "file":
            urls = (entry.get("download_urls") or {}).get("File") or []
            url = str(urls[0].get("file")) if urls and urls[0].get("file") else None
            resources.append(
                ResourceDTO(
                    provider_resource_id=rid, asset_type="file", filename=filename, url=url
                )
            )
        elif asset_type == "sourcecode":
            urls = (entry.get("download_urls") or {}).get("SourceCode") or []
            url = str(urls[0].get("file")) if urls and urls[0].get("file") else None
            resources.append(
                ResourceDTO(
                    provider_resource_id=rid,
                    asset_type="sourcecode",
                    filename=filename,
                    url=url,
                )
            )
        elif asset_type == "ebook":
            urls = (entry.get("download_urls") or {}).get("E-Book") or []
            url = str(urls[0].get("file")) if urls and urls[0].get("file") else None
            resources.append(
                ResourceDTO(
                    provider_resource_id=rid, asset_type="e-book", filename=filename, url=url
                )
            )
        elif asset_type == "presentation":
            urls = (entry.get("download_urls") or {}).get("Presentation") or []
            url = str(urls[0].get("file")) if urls and urls[0].get("file") else None
            resources.append(
                ResourceDTO(
                    provider_resource_id=rid,
                    asset_type="presentation",
                    filename=filename,
                    url=url,
                )
            )
        elif asset_type == "externallink":
            resources.append(
                ResourceDTO(
                    provider_resource_id=rid,
                    asset_type="externallink",
                    filename=filename,
                    url=str(entry.get("external_url", "")),
                )
            )
        elif asset_type == "article":
            resources.append(
                ResourceDTO(
                    provider_resource_id=rid,
                    asset_type="article",
                    filename=filename,
                    url=None,
                    body_html=str(entry.get("body", "")),
                )
            )
        # Unknown types are silently skipped (logged at adapter level if needed).
    return resources


def _parse_dash_variants(asset: dict[str, Any]) -> list[StreamVariantDTO]:
    """Plan M2.10: emit DASH variants for Widevine-protected lectures.
    Udemy's media_sources entry for DRM content has type "application/dash+xml".
    """
    variants: list[StreamVariantDTO] = []
    for ms in asset.get("media_sources") or []:
        ms_type = str(ms.get("type", "")).lower()
        ms_src = str(ms.get("src", ""))
        if "dash" in ms_type or ms_type.endswith("/xml") or ".mpd" in ms_src:
            variants.append(
                StreamVariantDTO(
                    quality_label="auto",
                    height=None,
                    width=None,
                    kind=StreamKind.DASH,
                    url=ms_src,
                )
            )
    return variants


def parse_lecture_detail(payload: dict[str, Any]) -> LectureDetailDTO:
    asset = payload.get("asset") or {}
    drm_status = classify_lecture_asset(asset)

    variants: list[StreamVariantDTO] = []
    if drm_status == DrmStatus.CLEAR:
        variants = _parse_progressive_variants(asset)
    elif drm_status == DrmStatus.AES128_PENDING_MANIFEST:
        variants = _parse_hls_variants(asset)
    elif drm_status == DrmStatus.WIDEVINE:
        # Plan M2.10 Decision #6: emit DASH variants so the Manifest stage
        # has a URL to follow. Whether we can decrypt is decided after the
        # MPD parse + keystore lookup in Manifest.
        variants = _parse_dash_variants(asset)
    # SAMPLE_AES / NO_STREAM → no variants

    return LectureDetailDTO(
        provider_lecture_id=str(payload["id"]),
        title=str(payload.get("title", "")),
        duration_seconds=asset.get("length"),
        drm_status=drm_status,
        variants=tuple(variants),
        subtitles=tuple(_parse_subtitles(asset)),
        resources=tuple(_parse_resources(payload)),
    )
