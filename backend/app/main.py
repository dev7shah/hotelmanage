import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    booking_events,
    cleaners,
    demo,
    health,
    requests,
    rooms,
    tasks,
)
from app.api.access import require_booking_sender, require_local_reviewer, require_reviewer
from app.config import LOCAL_FRONTEND_ORIGINS, get_settings
from app.errors import AppError

logger = logging.getLogger(__name__)


def create_app(*, local_development: bool = False) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Butler AI Housekeeping Board",
        version="0.1.0",
        description="Housekeeping operations API for room turns, cleaner assignment, and requests.",
        max_body_size=64 * 1024,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(LOCAL_FRONTEND_ORIGINS)
        if local_development
        else settings.allowed_origins_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Hotel-Timezone",
            "X-Hotel-Checkin-Time",
            "X-Hotel-Checkout-Time",
            "X-Server-Time",
            "X-Board-Snapshot-Time",
            "X-Total-Count",
        ],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "code": "INTERNAL_ERROR"},
        )

    app.include_router(health.router)
    reviewer_access = require_local_reviewer if local_development else require_reviewer
    for router in (rooms.router, cleaners.router, tasks.router, requests.router, demo.router):
        app.include_router(router, dependencies=[Depends(reviewer_access)])
    app.include_router(booking_events.router, dependencies=[Depends(require_booking_sender)])

    return app


app = create_app()
