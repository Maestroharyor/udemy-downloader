"""DTOs — provider-agnostic, immutable, stdlib-only (spec §6)."""

from udemy_downloader.dtos.catalog import (
    CourseStructureDTO,
    CourseSummaryDTO,
    LectureSummaryDTO,
    SectionDTO,
)
from udemy_downloader.dtos.events import (
    DiskLowEvent,
    DiskRecoveredEvent,
    DownloadCompletedEvent,
    DownloadFailedEvent,
    DownloadProgressEvent,
    DownloadQueuedEvent,
    DownloadStartedEvent,
    ProviderEndpointFailedEvent,
    SessionExpiredEvent,
)
from udemy_downloader.dtos.lecture import (
    DrmStatus,
    LectureDetailDTO,
    ResolvedStreamDTO,
    ResourceDTO,
    StreamKind,
    StreamVariantDTO,
    SubtitleTrackDTO,
)
from udemy_downloader.dtos.session import AccountInfoDTO, SessionDTO, SessionValidation

__all__ = [
    "AccountInfoDTO",
    "CourseStructureDTO",
    "CourseSummaryDTO",
    "DiskLowEvent",
    "DiskRecoveredEvent",
    "DownloadCompletedEvent",
    "DownloadFailedEvent",
    "DownloadProgressEvent",
    "DownloadQueuedEvent",
    "DownloadStartedEvent",
    "DrmStatus",
    "LectureDetailDTO",
    "LectureSummaryDTO",
    "ProviderEndpointFailedEvent",
    "ResolvedStreamDTO",
    "ResourceDTO",
    "SectionDTO",
    "SessionDTO",
    "SessionExpiredEvent",
    "SessionValidation",
    "StreamKind",
    "StreamVariantDTO",
    "SubtitleTrackDTO",
]
