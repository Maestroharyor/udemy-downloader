"""/auth — bearer-token paste page (spec Method B, plan M1.9)."""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

router = APIRouter(prefix="/auth")


@router.get("", response_class=HTMLResponse)
async def auth_page(request: Request) -> Response:
    sessions = await request.app.state.session_service.list_sessions()
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "auth/paste.html",
        {"sessions": sessions, "result": None},
    )


@router.post("", response_class=HTMLResponse)
async def submit_token(request: Request, access_token: str = Form(...)) -> Response:
    result = await request.app.state.session_service.import_bearer_token(access_token)
    sessions = await request.app.state.session_service.list_sessions()
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "auth/paste.html",
        {"sessions": sessions, "result": result},
    )


@router.post("/{session_id}/delete")
async def delete_session(request: Request, session_id: int) -> RedirectResponse:
    await request.app.state.session_service.delete(session_id)
    return RedirectResponse("/auth", status_code=303)
