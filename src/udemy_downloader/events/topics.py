"""Canonical event topic names (spec §7.3)."""

from __future__ import annotations

from typing import Final

DOWNLOAD_QUEUED: Final = "download.queued"
DOWNLOAD_STARTED: Final = "download.started"
DOWNLOAD_PROGRESS: Final = "download.progress"
DOWNLOAD_COMPLETED: Final = "download.completed"
DOWNLOAD_FAILED: Final = "download.failed"

DISK_LOW: Final = "disk.low"
DISK_RECOVERED: Final = "disk.recovered"

SESSION_IMPORTED: Final = "session.imported"
SESSION_VALIDATED: Final = "session.validated"
SESSION_EXPIRED: Final = "session.expired"
SESSION_REFRESHED: Final = "session.refreshed"

COURSE_METADATA_UPDATED: Final = "course.metadata.updated"

PROVIDER_ENDPOINT_FAILED: Final = "provider.endpoint.failed"
PROVIDER_ADAPTER_UNHEALTHY: Final = "provider.adapter.unhealthy"
