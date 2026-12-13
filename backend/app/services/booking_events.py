from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import DEMO_RESET_LOCK_ID
from app.errors import ConflictError, NotFoundError
from app.models import (
    BookingEvent,
    BookingEventType,
    BookingProcessingResult,
    Room,
    RoomStatus,
    Task,
    TaskStatus,
)
from app.schemas import BookingEventIn, BookingEventOut
from app.services.rooms import turn_room_over


def _duplicate(db: Session, event: BookingEvent, payload: BookingEventIn) -> BookingEventOut:
    room = db.get_one(Room, event.room_id)
    if (
        room.number != payload.room
        or event.type != payload.type
        or event.occurred_at != payload.occurred_at
    ):
        raise ConflictError("EVENT_ID_CONFLICT", "This event ID was used for a different update.")
    return BookingEventOut(
        event_id=event.event_id, room=room.number, outcome="duplicate", room_status=room.status
    )


def reconcile_booking_event(db: Session, payload: BookingEventIn) -> BookingEventOut:
    with db.begin():
        # Reset takes the exclusive version of this lock before locking any rooms.
        if db.get_bind().dialect.name == "postgresql":
            db.execute(select(func.pg_advisory_xact_lock_shared(DEMO_RESET_LOCK_ID)))

        existing = db.get(BookingEvent, payload.event_id)
        if existing is not None:
            return _duplicate(db, existing, payload)

        room = db.scalar(select(Room).where(Room.number == payload.room).with_for_update())
        if room is None:
            raise NotFoundError("ROOM_NOT_FOUND", f"Room {payload.room} not found")

        occurred_at = payload.occurred_at.astimezone(UTC)
        is_checkin = payload.type == BookingEventType.CHECKIN
        incoming = (occurred_at, payload.event_id)
        if room.last_booking_event_at is not None and incoming <= (
            room.last_booking_event_at,
            room.last_booking_event_id or "",
        ):
            outcome = BookingProcessingResult.IGNORED_STALE
        elif not is_checkin and room.status == RoomStatus.READY:
            outcome = BookingProcessingResult.IGNORED_REDUNDANT
        else:
            outcome = BookingProcessingResult.APPLIED

        now = datetime.now(UTC)
        try:
            # Claim the unique ID before touching tasks. The savepoint also covers competing
            # requests that use the same event ID for different rooms.
            with db.begin_nested():
                db.add(
                    BookingEvent(
                        event_id=payload.event_id,
                        room_id=room.id,
                        type=payload.type,
                        occurred_at=occurred_at,
                        received_at=now,
                        processing_result=outcome,
                    )
                )
                db.flush()
        except IntegrityError:
            existing = db.get(BookingEvent, payload.event_id)
            if existing is None:
                raise
            return _duplicate(db, existing, payload)

        if outcome != BookingProcessingResult.IGNORED_STALE:
            room.last_booking_event_at, room.last_booking_event_id = incoming
            if is_checkin:
                db.execute(
                    update(Task)
                    .where(Task.room_id == room.id, Task.status == TaskStatus.PENDING)
                    .values(status=TaskStatus.CANCELLED)
                )
                room.status = RoomStatus.OCCUPIED
                room.current_stay_id = f"stay_{uuid4().hex}"
                room.updated_at = now
                hotel_tz = get_settings().hotel_tz
                if room.next_arrival_at is not None and (
                    room.next_arrival_at.astimezone(hotel_tz).date()
                    <= occurred_at.astimezone(hotel_tz).date()
                ):
                    room.next_arrival_at = None
            elif room.status == RoomStatus.OCCUPIED:
                turn_room_over(db, room, now)

        return BookingEventOut(
            event_id=payload.event_id, room=room.number, outcome=outcome, room_status=room.status
        )
