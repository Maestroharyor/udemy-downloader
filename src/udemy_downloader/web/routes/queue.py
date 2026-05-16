"""/queue — list queue items + actions."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

router = APIRouter(prefix="/queue")


@router.get("", response_class=HTMLResponse)
async def queue_page(request: Request) -> Response:
    items = await request.app.state.queue_service.list_visible()
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "queue/index.html",
        {"items": items},
    )


@router.post("/lecture/{lecture_id}")
async def enqueue_lecture(request: Request, lecture_id: int) -> RedirectResponse:
    await request.app.state.queue_service.enqueue_lecture(lecture_id)
    return RedirectResponse("/queue", status_code=303)


@router.post("/section/{section_id}")
async def enqueue_section(request: Request, section_id: int) -> RedirectResponse:
    await request.app.state.queue_service.enqueue_section(section_id)
    return RedirectResponse("/queue", status_code=303)


@router.post("/course/{course_id}")
async def enqueue_course(request: Request, course_id: int) -> RedirectResponse:
    items = await request.app.state.queue_service.enqueue_course(course_id)
    if not items:
        raise HTTPException(status_code=404, detail="no lectures in course")
    return RedirectResponse("/queue", status_code=303)


@router.post("/run-once", response_class=HTMLResponse)
async def run_once(request: Request) -> Response:
    """Process every currently-pending queue item synchronously. Used for the
    "drain queue" button in the dev UI; in production the worker pool runs in
    the background.
    """
    pool = request.app.state.worker_pool
    processed = await pool.drain_once()
    items = await request.app.state.queue_service.list_visible()
    return request.app.state.templates.TemplateResponse(  # type: ignore[no-any-return]
        request,
        "queue/index.html",
        {"items": items, "processed": processed},
    )
