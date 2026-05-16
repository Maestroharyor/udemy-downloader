"""Repositories — the only layer that issues SQL (spec §5)."""

from udemy_downloader.db.repositories.courses import (
    CourseRepo,
    LectureInput,
    LectureRepo,
    SectionInput,
)
from udemy_downloader.db.repositories.downloads import DownloadRepo
from udemy_downloader.db.repositories.endpoint_state import EndpointStateRepo
from udemy_downloader.db.repositories.providers import ProviderRepo
from udemy_downloader.db.repositories.queue import QueueRepo
from udemy_downloader.db.repositories.sessions import SessionRepo

__all__ = [
    "CourseRepo",
    "DownloadRepo",
    "EndpointStateRepo",
    "LectureInput",
    "LectureRepo",
    "ProviderRepo",
    "QueueRepo",
    "SectionInput",
    "SessionRepo",
]
