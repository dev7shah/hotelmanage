import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    booking_events,
    cleaners,
    demo,
    guest_portal,
    health,
    requests,
    rooms,
    tasks,
    whatsapp,
)
from app.config import get_settings
from app.errors import AppError

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Butler AI Housekeeping Board",
        version="0.1.0",
        description="Housekeeping operations API for room turns, cleaner assignment, and requests.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Hotel-Timezone", "X-Server-Time", "X-Board-Snapshot-Time"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "code": "INTERNAL_ERROR"},
        )

    app.include_router(health.router)
    app.include_router(rooms.router)
    app.include_router(cleaners.router)
    app.include_router(tasks.router)
    app.include_router(requests.router)
    app.include_router(guest_portal.router)
    app.include_router(whatsapp.router)
    app.include_router(demo.router)
    app.include_router(booking_events.router)

    return app


app = create_app()
