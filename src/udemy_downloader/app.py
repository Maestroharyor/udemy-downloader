"""FastAPI application factory.

Lifespan: ensure storage tree, init DB (WAL + integrity check), copy bundled
endpoint registry, build ProviderRegistry + queue/download services + worker
pool, register cleanup. Routes get DB/services via `request.app.state` (no
global singletons in routes — testable).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from udemy_downloader import __version__
from udemy_downloader.config.paths import db_path, ensure_storage_layout
from udemy_downloader.config.settings import get_settings
from udemy_downloader.db.engine import Database
from udemy_downloader.dtos import SessionDTO
from udemy_downloader.engine.ffmpeg import find_ffmpeg
from udemy_downloader.engine.mp4decrypt import find_mp4decrypt
from udemy_downloader.engine.pipeline import PipelineContext
from udemy_downloader.engine.pool import WorkerPool, WorkerPoolConfig
from udemy_downloader.events.bus import get_event_bus
from udemy_downloader.services import (
    CatalogService,
    CourseService,
    DownloadService,
    ProviderRegistry,
    QueueService,
    SessionService,
)
from udemy_downloader.services.disk_service import DiskGuard
from udemy_downloader.web.routes import auth, courses, home, queue, sse

_PACKAGE_ROOT = Path(__file__).resolve().parent
TEMPLATES_DIR = _PACKAGE_ROOT / "web" / "templates"
STATIC_DIR = _PACKAGE_ROOT / "web" / "static"
TESTS_CASSETTE_DIR_ENV = "CASSETTE_DIR"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    ensure_storage_layout(settings.storage_root)

    db = Database(f"sqlite+aiosqlite:///{db_path(settings.storage_root).as_posix()}")
    await db.initialise()
    await db.integrity_check()

    cassette_dir_env = os.environ.get(TESTS_CASSETTE_DIR_ENV)
    cassette_dir = Path(cassette_dir_env) if cassette_dir_env else None
    registry = ProviderRegistry(settings, db, cassette_dir=cassette_dir)
    await registry.initialise()

    queue_service = QueueService(db)
    download_service = DownloadService(db, adapter_version=registry.adapter.adapter_version)
    course_service = CourseService(db, registry)
    from udemy_downloader.services.keystore_service import KeystoreService
    keystore = KeystoreService(settings.storage_root)
    bus = get_event_bus()

    # Tool detection — FFmpeg is required (queue blocks if absent); mp4decrypt
    # is optional (only DRM lectures need it; per-lecture failure at dispatch).
    import logging as _log

    _logger = _log.getLogger(__name__)
    ffmpeg_resolved = find_ffmpeg(settings.ffmpeg_path) or ""
    if ffmpeg_resolved:
        _logger.info("ffmpeg detected at %s", ffmpeg_resolved)
    else:
        _logger.warning("ffmpeg NOT on PATH — download queue will refuse to start")

    mp4decrypt_resolved = find_mp4decrypt(settings.mp4decrypt_path) or ""
    if mp4decrypt_resolved:
        _logger.info("mp4decrypt detected at %s", mp4decrypt_resolved)
    else:
        _logger.warning(
            "mp4decrypt NOT on PATH — DRM lectures will fail with mp4decrypt_missing "
            "(non-DRM lectures continue normally). Install Bento4 to enable Widevine."
        )

    session_service = SessionService(settings, db, registry)
    active_session = await session_service.get_active_session_dto()
    pipeline_ctx = PipelineContext(
        db=db,
        adapter=registry.adapter,
        session=active_session or SessionDTO(provider="udemy", access_token=""),
        download_service=download_service,
        course_service=course_service,
        event_bus=bus,
        storage_root=settings.storage_root,
        ffmpeg_path=ffmpeg_resolved,
        mp4decrypt_path=mp4decrypt_resolved,
        keystore=keystore,
    )
    worker_pool = WorkerPool(
        pipeline_ctx,
        queue_service,
        WorkerPoolConfig(workers=settings.download_workers),
        # Re-resolve the active session before each queue item. Fixes the
        # stale-token bug where the lifespan captured an empty token at
        # startup and the user pasted theirs afterwards.
        session_provider=session_service.get_active_session_dto,
    )

    app.state.db = db
    app.state.provider_registry = registry
    app.state.session_service = session_service
    app.state.catalog_service = CatalogService(db, registry)
    app.state.course_service = course_service
    app.state.queue_service = queue_service
    app.state.download_service = download_service
    app.state.worker_pool = worker_pool
    app.state.pipeline_ctx = pipeline_ctx
    app.state.disk_guard = DiskGuard(settings.storage_root, bus)

    # Crash-resume: orphan downloads in non-terminal states are still in `temp/`
    # somewhere; the worker pool's drain_once() picks them up alongside any
    # newly-claimed queue items because they're still attached to a queue item
    # that hasn't been transitioned to a terminal state. We just log how many
    # were detected on startup so the user can see it in logs.
    orphans = await download_service.list_orphans()
    if orphans:
        import logging

        logging.getLogger(__name__).info(
            "crash-resume: %d non-terminal downloads detected", len(orphans)
        )

    try:
        yield
    finally:
        await worker_pool.stop()
        await registry.close()
        await db.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="udemy-downloader",
        version=__version__,
        description="Local-first offline manager for Udemy courses you've enrolled in.",
        lifespan=_lifespan,
    )

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    app.state.templates = templates
    app.state.settings = settings

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(home.router)
    app.include_router(auth.router)
    app.include_router(courses.router)
    app.include_router(queue.router)
    app.include_router(sse.router)

    return app
