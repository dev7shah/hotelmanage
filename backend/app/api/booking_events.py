from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import BookingEventIn, BookingEventOut
from app.services.booking_events import reconcile_booking_event

router = APIRouter(prefix="/api/v1/booking-events", tags=["booking-events"])


@router.post("", response_model=BookingEventOut)
def submit_booking_event(
    payload: BookingEventIn, db: Annotated[Session, Depends(get_db)]
) -> BookingEventOut:
    return reconcile_booking_event(db, payload)
