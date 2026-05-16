"""Phase 1 def-of-done (plan M1.11).

`PROVIDER_MODE=replay` end-to-end: paste a fixture token, browse `/courses`,
drill into a course, see structure with DRM badges. No live network.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from udemy_downloader.app import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A booted app — lifespan runs DB init, registry, services."""
    with TestClient(create_app()) as client:
        yield client


def test_home_renders(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200


def test_auth_page_renders(client: TestClient) -> None:
    response = client.get("/auth")
    assert response.status_code == 200
    assert "access_token" in response.text


def test_paste_bearer_token_validates_and_persists(client: TestClient) -> None:
    response = client.post("/auth", data={"access_token": "fake-token-from-devtools"})
    assert response.status_code == 200
    assert "Saved" in response.text


def test_full_phase1_flow(client: TestClient) -> None:
    """Paste token → refresh catalog → list courses → drill into course → see structure."""
    # 1. Paste token
    r = client.post("/auth", data={"access_token": "fake-token"})
    assert r.status_code == 200

    # 2. /courses is empty before refresh
    r = client.get("/courses")
    assert r.status_code == 200
    assert "No courses yet" in r.text

    # 3. Refresh from Udemy (cassettes serve the catalog)
    r = client.post("/courses/refresh")
    assert r.status_code == 200
    # All three courses from the cassettes should appear
    assert "Bought Python Course" in r.text
    assert "Personal Plan Only Course" in r.text
    assert "Shared Course" in r.text  # appeared in both endpoints, dedup'd

    # 4. /courses now lists them
    r = client.get("/courses")
    assert "Bought Python Course" in r.text

    # 5. Drill into a course detail page (course id may be 1, 2, or 3 — find by title)
    # Find the first course's database id by visiting its detail page through links.
    # Easier: refresh structure for a known provider_course_id (1001).
    # First, find the DB id by parsing the list page.
    import re

    match = re.search(r"/courses/(\d+)", r.text)
    assert match is not None, "no course link found"
    course_id = int(match.group(1))

    # 6. Detail page renders (structure not loaded yet)
    r = client.get(f"/courses/{course_id}")
    assert r.status_code == 200

    # 7. Refresh structure
    r = client.post(f"/courses/{course_id}/refresh")
    assert r.status_code == 200
    # Cassette has a "Getting started" section with "Welcome" lecture
    assert "Getting started" in r.text or "Foundations" in r.text or "Variables" in r.text


def test_phase1_drm_lecture_shows_badge(client: TestClient) -> None:
    """A Personal Plan DRM-protected lecture renders the stream-only badge."""
    # Paste token + refresh catalog so courses exist in DB.
    client.post("/auth", data={"access_token": "fake-token"})
    client.post("/courses/refresh")

    # Seed a lecture row with drm_status=widevine via the course service so the
    # detail page has something to render the badge against. We do this by
    # calling the structure-refresh on course 1001 first to create lecture rows,
    # then directly mutating one row's drm_status. Phase 2's pipeline will set
    # this column from the analyzer; here we simulate the post-pipeline state.
    import asyncio

    async def _seed() -> int:
        from sqlalchemy import select

        from udemy_downloader.db.models import Course, Lecture
        from udemy_downloader.dtos import SessionDTO

        app_state = client.app.state  # type: ignore[attr-defined]
        session = SessionDTO(provider="udemy", access_token="fake")
        async with app_state.db.session_scope() as s:
            course_1001 = (
                await s.execute(select(Course).where(Course.provider_course_id == "1001"))
            ).scalar_one()
        course_id_inner: int = course_1001.id
        await app_state.course_service.refresh_structure(session, course_id_inner)
        async with app_state.db.write_scope() as s:
            lec = (
                await s.execute(select(Lecture).order_by(Lecture.id).limit(1))
            ).scalar_one()
            lec.drm_status = "widevine"
        return course_id_inner

    course_id = asyncio.new_event_loop().run_until_complete(_seed())
    r = client.get(f"/courses/{course_id}")
    assert r.status_code == 200
    # Plan M2.10 Decision #6: Widevine badge changed from mobile-app pointer
    # to 'supply a key' message.
    assert "Widevine DRM" in r.text
    assert "supply a key" in r.text
