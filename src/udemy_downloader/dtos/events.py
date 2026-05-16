"""Event payload DTOs — flow over the in-process event bus.

Spec §7.3 lists canonical events; payloads here are the *minimum* fields
each event carries. Subscribers should ignore unknown fields (adapters may
extend payloads with debug info).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DownloadProgressEvent:
    download_id: int
    segments_completed: int
    segments_total: int
    bytes_downloaded: int


@dataclass(frozen=True, slots=True)
class DownloadStartedEvent:
    download_id: int
    lecture_id: int


@dataclass(frozen=True, slots=True)
class DownloadCompletedEvent:
    download_id: int
    lecture_id: int
    file_path: str


@dataclass(frozen=True, slots=True)
class DownloadFailedEvent:
    download_id: int
    lecture_id: int
    error_code: str
    error_message: str
    retryable: bool


@dataclass(frozen=True, slots=True)
class DownloadQueuedEvent:
    queue_item_id: int
    lecture_id: int


@dataclass(frozen=True, slots=True)
class DiskLowEvent:
    free_bytes: int
    threshold_bytes: int


@dataclass(frozen=True, slots=True)
class DiskRecoveredEvent:
    free_bytes: int


@dataclass(frozen=True, slots=True)
class SessionExpiredEvent:
    session_id: int
    provider: str


@dataclass(frozen=True, slots=True)
class ProviderEndpointFailedEvent:
    endpoint_name: str
    status_code: int | None
    error: str
