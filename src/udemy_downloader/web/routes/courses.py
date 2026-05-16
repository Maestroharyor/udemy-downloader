"""/courses + /courses/{id} — catalog grid + course detail."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from udemy_downloader.web.strings import BADGE_TEXT_BY_ERROR_CODE

router = APIRouter(prefix="/courses")


def _badge_text_for(drm_status: str | None) -> str | None:
    """Map a lecture's drm_status (column) to the user-facing badge text.

    Plan M2.10 Decision #6: Widevine lectures show 'supply a key' instead of
    the legacy 'use mobile app' message. SAMPLE-AES keeps the mobile-app pointer.
    """
    if drm_status is None:
        return None
    error_code = {
        "widevine": "widevine_no_key",            # default: keystore may be empty
        "widevine_decryptable": None,             # has key — no badge needed
        "sample_aes": "sample_aes",
        "aes128_unsupported": "widevine_no_key",  # edge case; same message
    }.get(drm_status)
    if error_code is None:
        return None
    return BADGE_TEXT_BY_ERROR_CODE.get(error_code)


@router.get("", response_class=HTMLResponse)
async def list_courses(request: Request) -> Response:
    courses = await request.app.state.catalog_service.list_courses()
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "courses/list.html",
        {"courses": courses},
    )


@router.post("/refresh", response_class=HTMLResponse)
async def refresh_catalog(request: Request) -> Response:
    session = await request.app.state.session_service.get_active_session_dto()
    if session is None:
        raise HTTPException(status_code=400, detail="no active session — import one at /auth")
    count = await request.app.state.catalog_service.refresh(session)
    courses = await request.app.state.catalog_service.list_courses()
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "courses/list.html",
        {"courses": courses, "refresh_count": count},
    )


@router.get("/{course_id}", response_class=HTMLResponse)
async def course_detail(request: Request, course_id: int) -> Response:
    course = await request.app.state.course_service.get_with_structure(course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="course not found")
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "courses/detail.html",
        {"course": course, "badge_text_for": _badge_text_for},
    )


@router.post("/{course_id}/refresh", response_class=HTMLResponse)
async def refresh_structure(request: Request, course_id: int) -> Response:
    session = await request.app.state.session_service.get_active_session_dto()
    if session is None:
        raise HTTPException(status_code=400, detail="no active session")
    await request.app.state.course_service.refresh_structure(session, course_id)
    course = await request.app.state.course_service.get_with_structure(course_id)
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "courses/detail.html",
        {"course": course, "badge_text_for": _badge_text_for},
    )
