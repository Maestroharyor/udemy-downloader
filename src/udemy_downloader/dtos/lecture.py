"""Lecture-detail DTOs — what the engine consumes to plan a download."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class StreamKind(StrEnum):
    PROGRESSIVE_MP4 = "progressive_mp4"
    HLS = "hls"
    DASH = "dash"  # Plan M2.10: Widevine transport


class DrmStatus(StrEnum):
    """Classification produced by the DRM detector and refined by stages.

    After M2.10 Decision #6:
    - `widevine` — detected, requires user-supplied key in keystore to download
    - `widevine_decryptable` — keystore has the KID (set by Manifest stage)
    - `aes128_pending` — HLS lecture; encryption decided after master playlist scan
    - `aes128_decryptable` — keystore has the URI key (set by Manifest stage)
    - `aes128_unsupported` — kept as alias for backward-compat, no longer used
    - `sample_aes` — out of scope (stream-only)
    - `no_stream` — quiz/article/etc; nothing to download
    """

    CLEAR = "clear"
    AES128_PENDING_MANIFEST = "aes128_pending"
    AES128_DECRYPTABLE = "aes128_decryptable"  # M2.10: keystore lookup pending
    AES128_UNSUPPORTED = "aes128_unsupported"  # legacy, kept for compat
    SAMPLE_AES = "sample_aes"
    WIDEVINE = "widevine"
    WIDEVINE_DECRYPTABLE = "widevine_decryptable"  # M2.10: keystore has KID
    NO_STREAM = "no_stream"


@dataclass(frozen=True, slots=True)
class StreamVariantDTO:
    """One playable variant — quality + URL pointing to manifest or progressive file."""

    quality_label: str  # "1080p" | "720p" | "auto" | etc.
    height: int | None
    width: int | None
    kind: StreamKind
    url: str  # progressive .mp4 or HLS master .m3u8


@dataclass(frozen=True, slots=True)
class SubtitleTrackDTO:
    language_code: str
    label: str
    url: str
    is_auto_generated: bool = False
    fmt: str = "vtt"  # "vtt" | "srt"


@dataclass(frozen=True, slots=True)
class ResourceDTO:
    provider_resource_id: str
    asset_type: str  # "file" | "sourcecode" | "e-book" | "presentation" | "externallink" | "article"
    filename: str
    url: str | None  # None for article (body inline), externallink (url is the body)
    body_html: str | None = None  # for article type
    size_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class LectureDetailDTO:
    """Full per-lecture data — what the pipeline operates on."""

    provider_lecture_id: str
    title: str
    duration_seconds: int | None
    drm_status: DrmStatus
    variants: tuple[StreamVariantDTO, ...] = field(default_factory=tuple)
    subtitles: tuple[SubtitleTrackDTO, ...] = field(default_factory=tuple)
    resources: tuple[ResourceDTO, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class ResolvedStreamDTO:
    """What the pipeline gets back from `resolve_stream`."""

    variant: StreamVariantDTO
    subtitles: tuple[SubtitleTrackDTO, ...]
