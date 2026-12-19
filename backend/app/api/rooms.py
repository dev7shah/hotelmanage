from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import RoomStatus
from app.schemas import (
    HotelOverviewOut,
    RoomBoardOut,
    RoomCheckoutIn,
    RoomDetailOut,
    RoomListPageOut,
    RoomSummaryOut,
)
from app.services import rooms as room_service

router = APIRouter(prefix="/api/v1/rooms", tags=["rooms"])


def _set_clock_headers(response: Response, snapshot_time: datetime) -> None:
    settings = get_settings()
    response.headers["X-Hotel-Timezone"] = settings.hotel_timezone
    response.headers["X-Hotel-Checkin-Time"] = settings.hotel_checkin_time.strftime("%H:%M")
    response.headers["X-Hotel-Checkout-Time"] = settings.hotel_checkout_time.strftime("%H:%M")
    response.headers["X-Server-Time"] = datetime.now(UTC).isoformat()
    response.headers["X-Board-Snapshot-Time"] = snapshot_time.isoformat()


@router.get("/overview", response_model=HotelOverviewOut)
def get_hotel_overview(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    at: Annotated[AwareDatetime | None, Query()] = None,
) -> HotelOverviewOut:
    snapshot_time = at.astimezone(UTC) if at is not None else datetime.now(UTC)
    overview = room_service.get_hotel_overview(db, now_utc=snapshot_time)
    _set_clock_headers(response, snapshot_time)
    return overview


@router.get("/board", response_model=RoomBoardOut)
def get_rooms_board(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    search: Annotated[str | None, Query(max_length=64)] = None,
    floor: Annotated[int | None, Query(ge=1, le=50)] = None,
    status: Annotated[RoomStatus | None, Query()] = None,
    cleaner_id: Annotated[int | None, Query(ge=1)] = None,
    unassigned: Annotated[bool, Query()] = False,
    arriving_today: Annotated[bool, Query()] = False,
    overdue: Annotated[bool, Query()] = False,
    has_pending_requests: Annotated[bool, Query()] = False,
    at: Annotated[AwareDatetime | None, Query()] = None,
) -> RoomBoardOut:
    snapshot_time = at.astimezone(UTC) if at is not None else datetime.now(UTC)
    board = room_service.get_rooms_board(
        db,
        now_utc=snapshot_time,
        search=search,
        floor=floor,
        status=status,
        cleaner_id=cleaner_id,
        unassigned=unassigned,
        arriving_today=arriving_today,
        overdue=overdue,
        has_pending_requests=has_pending_requests,
    )
    _set_clock_headers(response, snapshot_time)
    return board


@router.get("/list", response_model=RoomListPageOut)
def get_rooms_list(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    search: Annotated[str | None, Query(max_length=64)] = None,
    floor: Annotated[int | None, Query(ge=1, le=50)] = None,
    status: Annotated[RoomStatus | None, Query()] = None,
    cleaner_id: Annotated[int | None, Query(ge=1)] = None,
    unassigned: Annotated[bool, Query()] = False,
    arriving_today: Annotated[bool, Query()] = False,
    overdue: Annotated[bool, Query()] = False,
    has_pending_requests: Annotated[bool, Query()] = False,
    sort: Annotated[str, Query()] = "priority",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
    at: Annotated[AwareDatetime | None, Query()] = None,
) -> RoomListPageOut:
    snapshot_time = at.astimezone(UTC) if at is not None else datetime.now(UTC)
    page = room_service.list_rooms_paginated(
        db,
        now_utc=snapshot_time,
        search=search,
        floor=floor,
        status=status,
        cleaner_id=cleaner_id,
        unassigned=unassigned,
        arriving_today=arriving_today,
        overdue=overdue,
        has_pending_requests=has_pending_requests,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    _set_clock_headers(response, snapshot_time)
    return page


@router.get("", response_model=list[RoomSummaryOut])
def get_rooms(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[RoomStatus | None, Query()] = None,
) -> list[RoomSummaryOut]:
    snapshot_time = datetime.now(UTC)
    rooms = room_service.list_rooms(db, status=status, now_utc=snapshot_time)
    _set_clock_headers(response, snapshot_time)
    return rooms


@router.get("/{room_id}", response_model=RoomDetailOut)
def get_room_detail(
    room_id: int,
    db: Annotated[Session, Depends(get_db)],
    tasks_limit: Annotated[int, Query(ge=1, le=100)] = 50,
    tasks_offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
    at: Annotated[AwareDatetime | None, Query()] = None,
) -> RoomDetailOut:
    snapshot_time = at.astimezone(UTC) if at is not None else datetime.now(UTC)
    return room_service.get_room_detail(
        db,
        room_id=room_id,
        now_utc=snapshot_time,
        tasks_limit=tasks_limit,
        tasks_offset=tasks_offset,
    )


@router.post("/{room_id}/checkout", response_model=RoomSummaryOut)
def checkout_room(
    room_id: int, db: Annotated[Session, Depends(get_db)], payload: RoomCheckoutIn
) -> RoomSummaryOut:
    return room_service.checkout_room(db, room_id=room_id, expected_stay_id=payload.stay_id)
