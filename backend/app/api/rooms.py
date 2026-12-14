from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import RoomStatus
from app.schemas import RoomCheckoutIn, RoomDetailOut, RoomSummaryOut
from app.services import rooms as room_service

router = APIRouter(prefix="/api/v1/rooms", tags=["rooms"])


@router.get("", response_model=list[RoomSummaryOut])
def get_rooms(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[RoomStatus | None, Query()] = None,
) -> list[RoomSummaryOut]:
    settings = get_settings()
    snapshot_time = datetime.now(UTC)
    rooms = room_service.list_rooms(db, status=status, now_utc=snapshot_time)
    response.headers["X-Hotel-Timezone"] = settings.hotel_timezone
    response.headers["X-Hotel-Checkin-Time"] = settings.hotel_checkin_time.strftime("%H:%M")
    response.headers["X-Hotel-Checkout-Time"] = settings.hotel_checkout_time.strftime("%H:%M")
    response.headers["X-Server-Time"] = datetime.now(UTC).isoformat()
    response.headers["X-Board-Snapshot-Time"] = snapshot_time.isoformat()
    return rooms


@router.get("/{room_id}", response_model=RoomDetailOut)
def get_room_detail(room_id: int, db: Annotated[Session, Depends(get_db)]) -> RoomDetailOut:
    return room_service.get_room_detail(db, room_id=room_id)


@router.post("/{room_id}/checkout", response_model=RoomSummaryOut)
def checkout_room(
    room_id: int, db: Annotated[Session, Depends(get_db)], payload: RoomCheckoutIn
) -> RoomSummaryOut:
    return room_service.checkout_room(db, room_id=room_id, expected_stay_id=payload.stay_id)
