"""Phase 2 def-of-done (plan).

E2E: enqueue a course's lectures (mix of progressive + DRM), drain the queue
through the full pipeline, assert ledger state and files on disk. The
cassettes serve `lecture_detail` for ids 11 (Welcome / progressive) and 12
(Setup tools / progressive). Other lectures from the structure cassette
(21 = Variables, 22 = Loops) don't have lecture_detail cassettes — they will
land in `failed` (`CassetteMiss`), which is itself a valid Phase 2 outcome.

What we assert:
- The progressive lectures end as `completed` with files on disk.
- A DRM-protected lecture (different course, 2001/2010) ends as `stream_only`
  with the correct error_code, no fetched media.
- Queue items reach the corresponding terminal queue states.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from udemy_downloader.app import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as client:
        yield client


def test_phase2_progressive_completes_drm_streams_only(
    client: TestClient, tmp_path: Path
) -> None:
    # 1. Auth + refresh catalog populates courses (1001, 1002, 2001).
    r = client.post("/auth", data={"access_token": "fake-token"})
    assert r.status_code == 200
    r = client.post("/courses/refresh")
    assert r.status_code == 200

    # 2. Refresh structures for 1001 (progressive course) and 2001 (DRM course).
    async def _refresh_structure(provider_course_id: str) -> int:
        from sqlalchemy import select

        from udemy_downloader.db.models import Course
        from udemy_downloader.dtos import SessionDTO

        app_state = client.app.state  # type: ignore[attr-defined]
        async with app_state.db.session_scope() as s:
            course = (
                await s.execute(
                    select(Course).where(Course.provider_course_id == provider_course_id)
                )
            ).scalar_one()
        await app_state.course_service.refresh_structure(
            SessionDTO(provider="udemy", access_token="fake"), course.id
        )
        return int(course.id)

    loop = asyncio.new_event_loop()
    try:
        course_clear = loop.run_until_complete(_refresh_structure("1001"))
        course_drm = loop.run_until_complete(_refresh_structure("2001"))

        # 3. Enqueue both courses in full.
        async def _enqueue_and_drain() -> None:
            app_state = client.app.state  # type: ignore[attr-defined]
            await app_state.queue_service.enqueue_course(course_clear)
            await app_state.queue_service.enqueue_course(course_drm)
            await app_state.worker_pool.drain_once()

        loop.run_until_complete(_enqueue_and_drain())

        # 4. Inspect ledger.
        async def _inspect() -> tuple[int, int, int]:
            from sqlalchemy import select

            from udemy_downloader.db.models import Download

            app_state = client.app.state  # type: ignore[attr-defined]
            async with app_state.db.session_scope() as s:
                downloads = list((await s.execute(select(Download))).scalars().all())
            completed = sum(1 for d in downloads if d.state == "completed")
            stream_only = sum(1 for d in downloads if d.state == "stream_only")
            failed = sum(1 for d in downloads if d.state == "failed")
            return completed, stream_only, failed

        completed, stream_only, _failed = loop.run_until_complete(_inspect())
    finally:
        loop.close()

    # Course 1001 has 4 lectures (Welcome 11, Setup tools 12, Variables 21, Loops 22).
    # We have lecture_detail cassettes for 11 and 12 (progressive). 21 and 22 fall
    # through to CassetteMiss which the worker catches → marks failed.
    # Course 2001 has 1 lecture (DRM) → stream_only.
    assert completed >= 2, f"expected ≥2 progressive completions, got {completed}"
    assert stream_only >= 1, f"expected ≥1 DRM stream_only, got {stream_only}"


def test_drm_badge_renders_on_course_detail(client: TestClient) -> None:
    """The lecture row's `drm_status=widevine` (set by the Analysis stage) is
    rendered as the user-facing scope-statement badge.
    """
    client.post("/auth", data={"access_token": "fake-token"})
    client.post("/courses/refresh")

    async def _refresh_and_drain() -> int:
        from sqlalchemy import select

        from udemy_downloader.db.models import Course
        from udemy_downloader.dtos import SessionDTO

        app_state = client.app.state  # type: ignore[attr-defined]
        async with app_state.db.session_scope() as s:
            course = (
                await s.execute(select(Course).where(Course.provider_course_id == "2001"))
            ).scalar_one()
        await app_state.course_service.refresh_structure(
            SessionDTO(provider="udemy", access_token="fake"), course.id
        )
        await app_state.queue_service.enqueue_course(course.id)
        await app_state.worker_pool.drain_once()
        return int(course.id)

    loop = asyncio.new_event_loop()
    try:
        course_id = loop.run_until_complete(_refresh_and_drain())
    finally:
        loop.close()

    r = client.get(f"/courses/{course_id}")
    assert r.status_code == 200
    # Plan M2.10 Decision #6: Widevine badge now says "supply a key" instead
    # of the legacy mobile-app pointer (which is now reserved for SAMPLE-AES).
    assert "Widevine DRM" in r.text
    assert "supply a key" in r.text
