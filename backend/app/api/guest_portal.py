from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.extractor import ExtractorProtocol
from app.api.deps import get_extractor, get_rate_limiter
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import AppError
from app.models import Room
from app.rate_limit import RequestRateLimiter
from app.services.guest_portal import (
    CustomRequestIn,
    GuestPortalOut,
    GuestReceipt,
    GuestSession,
    QuickRequestIn,
    issue_guest_token,
    read_guest_portal,
    submit_custom_request,
    submit_quick_request,
    verify_guest_token,
)

router = APIRouter(prefix="/api/v1/guest", tags=["guest portal"])
bearer = HTTPBearer(auto_error=False)
Database = Annotated[Session, Depends(get_db)]
Configuration = Annotated[Settings, Depends(get_settings)]
Limiter = Annotated[RequestRateLimiter, Depends(get_rate_limiter)]


class DemoSessionOut(BaseModel):
    token: str


def guest_session(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Configuration,
) -> GuestSession:
    if credentials is None:
        raise AppError(401, "INVALID_GUEST_SESSION", "A room link is required to use room service.")
    return verify_guest_token(credentials.credentials, settings)


ActiveSession = Annotated[GuestSession, Depends(guest_session)]


@router.post("/demo-session", response_model=DemoSessionOut)
def open_demo_session(response: Response, db: Database, settings: Configuration) -> DemoSessionOut:
    if not settings.guest_demo_enabled:
        raise AppError(404, "DEMO_DISABLED", "The guest demo is unavailable.")
    response.headers["Cache-Control"] = "no-store"
    with db.begin():
        room = db.scalar(select(Room).where(Room.number == settings.guest_demo_room))
        if room is None:
            raise AppError(409, "DEMO_ROOM_UNAVAILABLE", "The demo room is unavailable.")
        return DemoSessionOut(token=issue_guest_token(room, settings, demo=True))


@router.get("", response_model=GuestPortalOut)
def get_guest_portal(
    response: Response, db: Database, settings: Configuration, session: ActiveSession
) -> GuestPortalOut:
    response.headers["Cache-Control"] = "no-store"
    return read_guest_portal(db, session, settings)


@router.post("/requests/quick", status_code=201, response_model=GuestReceipt)
def create_quick_request(
    payload: QuickRequestIn,
    response: Response,
    db: Database,
    settings: Configuration,
    session: ActiveSession,
    rate_limiter: Limiter,
) -> GuestReceipt:
    receipt, created = submit_quick_request(
        db, session, payload, settings, rate_limiter, channel="in_room"
    )
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "no-store"
    return receipt


@router.post("/requests/message", status_code=201, response_model=GuestReceipt)
def create_custom_request(
    payload: CustomRequestIn,
    response: Response,
    db: Database,
    settings: Configuration,
    session: ActiveSession,
    rate_limiter: Limiter,
    extractor: Annotated[ExtractorProtocol, Depends(get_extractor)],
) -> GuestReceipt:
    receipt, created = submit_custom_request(
        db,
        session,
        payload,
        settings,
        rate_limiter,
        extractor,
        channel="in_room",
    )
    response.status_code = 201 if created else 200
    response.headers["Cache-Control"] = "no-store"
    return receipt
