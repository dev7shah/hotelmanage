from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.extractor import ExtractorProtocol
from app.api.deps import get_extractor, get_rate_limiter
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import NotFoundError
from app.models import Room, RoomStatus
from app.rate_limit import RequestRateLimiter
from app.schemas import (
    GuestDemoRoomOut,
    GuestRequestCreateIn,
    GuestRequestOut,
    GuestRequestReceipt,
    GuestRequestResolveIn,
)
from app.services import requests as request_service

router = APIRouter(prefix="/api/v1/guest-requests", tags=["guest-requests"])


@router.post("", response_model=GuestRequestOut, status_code=status.HTTP_201_CREATED)
def submit_guest_request(
    payload: GuestRequestCreateIn,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    extractor: Annotated[ExtractorProtocol, Depends(get_extractor)],
    rate_limiter: Annotated[RequestRateLimiter, Depends(get_rate_limiter)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GuestRequestOut:
    result, created = request_service.submit_guest_request(
        db=db,
        payload=payload,
        extractor=extractor,
        rate_limiter=rate_limiter,
        settings=settings,
        client_ip=request.client.host if request.client else "unknown",
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return result


@router.post("/demo", response_model=GuestRequestReceipt, status_code=status.HTTP_201_CREATED)
def submit_guest_demo_request(
    result: Annotated[GuestRequestOut, Depends(submit_guest_request)],
) -> GuestRequestReceipt:
    return GuestRequestReceipt(processing_state=result.processing_state)


@router.get("", response_model=list[GuestRequestOut])
def list_guest_requests(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    floor: Annotated[int | None, Query(ge=1, le=50)] = None,
    room_id: Annotated[int | None, Query(ge=1)] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> list[GuestRequestOut]:
    items, total = request_service.list_guest_requests_page(
        db,
        status_filter=status_filter,
        floor=floor,
        room_id=room_id,
        search=search,
        limit=limit,
        offset=offset,
    )
    response.headers["X-Total-Count"] = str(total)
    return items


@router.get("/demo-rooms", response_model=list[GuestDemoRoomOut])
def list_demo_rooms(db: Annotated[Session, Depends(get_db)]) -> list[GuestDemoRoomOut]:
    with db.begin():
        rows = db.scalars(
            select(Room)
            .where(Room.status == RoomStatus.OCCUPIED, Room.current_stay_id.is_not(None))
            .order_by(Room.floor.asc(), Room.number.asc())
        ).all()
        return [
            GuestDemoRoomOut(
                room_id=room.id,
                number=room.number,
                stay_id=room.current_stay_id,
            )
            for room in rows
            if room.current_stay_id is not None
        ]


@router.get("/demo-room", response_model=GuestDemoRoomOut)
def get_demo_room(db: Annotated[Session, Depends(get_db)]) -> GuestDemoRoomOut:
    with db.begin():
        room = db.scalar(
            select(Room)
            .where(Room.status == RoomStatus.OCCUPIED, Room.current_stay_id.is_not(None))
            .order_by(Room.floor.asc(), Room.number.asc())
            .limit(1)
        )
        if room is None or room.current_stay_id is None:
            raise NotFoundError("NO_GUEST_ROOM", "No demo room has an active guest.")
        return GuestDemoRoomOut(room_id=room.id, number=room.number, stay_id=room.current_stay_id)


@router.get("/{request_id}", response_model=GuestRequestOut)
def get_guest_request(
    request_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> GuestRequestOut:
    return request_service.get_guest_request(db, request_id=request_id)


@router.post("/{request_id}/resolve", response_model=GuestRequestOut)
def resolve_guest_request(
    request_id: int,
    payload: GuestRequestResolveIn,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GuestRequestOut:
    return request_service.resolve_guest_request(
        db=db,
        request_id=request_id,
        payload=payload,
        settings=settings,
    )
