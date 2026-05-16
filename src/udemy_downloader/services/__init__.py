"""Service layer — orchestrates adapters + repositories. Routes/workers
call into here, not into adapters or repos directly (spec §5).
"""

from udemy_downloader.services.catalog_service import CatalogService
from udemy_downloader.services.course_service import CourseService
from udemy_downloader.services.download_service import DownloadService
from udemy_downloader.services.queue_service import QueueService
from udemy_downloader.services.registry_service import ProviderRegistry
from udemy_downloader.services.session_service import ImportResult, SessionService

__all__ = [
    "CatalogService",
    "CourseService",
    "DownloadService",
    "ImportResult",
    "ProviderRegistry",
    "QueueService",
    "SessionService",
]
