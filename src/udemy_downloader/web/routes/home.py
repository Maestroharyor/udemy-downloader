"""Home dashboard — stub for M1.1.

Renders a minimal page so the smoke test has something to assert against.
The real dashboard (adapter health, session state, queue counts) lands in
later milestones once the underlying services exist.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from udemy_downloader import __version__

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def home(request: Request) -> Response:
    templates = request.app.state.templates
    return templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "home.html",
        {"version": __version__},
    )


@router.get("/healthz", response_class=HTMLResponse)
async def healthz() -> HTMLResponse:
    return HTMLResponse("ok", status_code=200)
