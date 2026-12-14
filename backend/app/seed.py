import argparse
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import DEMO_RESET_LOCK_ID, SessionLocal
from app.models import (
    BookingEvent,
    Cleaner,
    GuestNote,
    GuestNoteType,
    GuestRequest,
    GuestRequestStatus,
    Room,
    RoomStatus,
    Task,
    TaskStatus,
    TaskType,
)


def hotel_day_end_utc(reference_utc: datetime, tz_name: str) -> datetime:
    """Return the exclusive end of the hotel-local day in UTC."""
    tz = ZoneInfo(tz_name)
    next_day = reference_utc.astimezone(tz).date() + timedelta(days=1)
    end_local = datetime.combine(next_day, time.min, tzinfo=tz)
    return end_local.astimezone(UTC)


def _new_stay_id() -> str:
    return f"stay_{uuid.uuid4().hex[:12]}"


def _populate_seed_data(session: Session) -> None:
    settings = get_settings()
    tz_name = settings.hotel_timezone
    now_utc = datetime.now(UTC)
    local_now = now_utc.astimezone(ZoneInfo(tz_name))

    def at_hotel_time(days: int, local_time: time) -> datetime:
        day = local_now.date() + timedelta(days=days)
        return datetime.combine(day, local_time, tzinfo=local_now.tzinfo).astimezone(UTC)

    today_check_in = at_hotel_time(0, settings.hotel_checkin_time)
    tomorrow_check_in = at_hotel_time(1, settings.hotel_checkin_time)

    cleaners = [
        Cleaner(name="Elena Rostova"),
        Cleaner(name="Mateo Silva"),
        Cleaner(name="Priya Nair"),
        Cleaner(name="Samira Chen"),
    ]
    session.add_all(cleaners)
    session.flush()
    cleaner_by_name = {c.name: c for c in cleaners}

    room_specs = [
        ("101", "Deluxe King", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("102", "Standard Queen", RoomStatus.READY, None, today_check_in),
        ("103", "Twin Room", RoomStatus.DIRTY, None, today_check_in),
        ("104", "Deluxe King", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("105", "Junior Suite", RoomStatus.DIRTY, None, today_check_in),
        ("106", "Standard Queen", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("107", "Accessible King", RoomStatus.READY, None, tomorrow_check_in),
        ("108", "Standard Queen", RoomStatus.DIRTY, None, tomorrow_check_in),
        ("109", "Twin Room", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("110", "Junior Suite", RoomStatus.READY, None, None),
    ]

    rooms: list[Room] = []
    for number, room_type, status, stay_id, next_arrival_at in room_specs:
        rooms.append(
            Room(
                number=number,
                room_type=room_type,
                status=status,
                current_stay_id=stay_id,
                next_arrival_at=next_arrival_at,
                created_at=now_utc,
                updated_at=now_utc,
            )
        )
    session.add_all(rooms)
    session.flush()
    room_by_num = {r.number: r for r in rooms}

    # One pending turnover task for each dirty room (103 intentionally unassigned)
    session.add_all(
        [
            Task(
                room_id=room_by_num["103"].id,
                stay_id=None,
                assigned_cleaner_id=None,
                type=TaskType.TURNOVER_CLEANING,
                description="Turnover cleaning",
                status=TaskStatus.PENDING,
                created_at=now_utc - timedelta(minutes=18),
            ),
            Task(
                room_id=room_by_num["105"].id,
                stay_id=None,
                assigned_cleaner_id=cleaner_by_name["Mateo Silva"].id,
                type=TaskType.TURNOVER_CLEANING,
                description="Turnover cleaning",
                status=TaskStatus.PENDING,
                created_at=now_utc - timedelta(minutes=12),
            ),
            Task(
                room_id=room_by_num["108"].id,
                stay_id=None,
                assigned_cleaner_id=cleaner_by_name["Priya Nair"].id,
                type=TaskType.TURNOVER_CLEANING,
                description="Turnover cleaning",
                status=TaskStatus.PENDING,
                created_at=now_utc - timedelta(minutes=6),
            ),
        ]
    )

    # Sample processed guest request -> open towel task + active skip_cleaning note on room 104
    r104 = room_by_num["104"]
    req_104_at = max(now_utc - timedelta(minutes=25), at_hotel_time(0, time.min))
    req_104_msg = "Can I have extra towels, and please skip cleaning today?"
    req_104_payload = {
        "tasks": [
            {
                "type": TaskType.AMENITY_DELIVERY,
                "description": "Deliver extra towels",
                "quantity": None,
                "source_excerpt": "Can I have extra towels",
            }
        ],
        "notes": [
            {
                "type": GuestNoteType.SKIP_CLEANING,
                "content": "Skip routine cleaning today",
                "duration": "today",
                "source_excerpt": "please skip cleaning today",
            }
        ],
        "needs_review": False,
        "review_reason": None,
    }
    req_104 = GuestRequest(
        room_id=r104.id,
        stay_id=r104.current_stay_id or "",
        channel="demo",
        original_message=req_104_msg,
        status=GuestRequestStatus.PROCESSED,
        extracted_payload=req_104_payload,
        created_at=req_104_at,
        processed_at=req_104_at,
    )
    session.add(req_104)
    session.flush()

    session.add(
        Task(
            room_id=r104.id,
            stay_id=r104.current_stay_id,
            assigned_cleaner_id=cleaner_by_name["Elena Rostova"].id,
            source_request_id=req_104.id,
            type=TaskType.AMENITY_DELIVERY,
            description="Deliver extra towels",
            quantity=None,
            status=TaskStatus.PENDING,
            created_at=req_104_at,
        )
    )
    session.add(
        GuestNote(
            room_id=r104.id,
            stay_id=r104.current_stay_id or "",
            source_request_id=req_104.id,
            type=GuestNoteType.SKIP_CLEANING,
            content="Skip routine cleaning today",
            valid_until=hotel_day_end_utc(now_utc, tz_name),
            created_at=req_104_at,
        )
    )

    # Sample needs_review request on room 106 so Review Inbox has an immediate example
    r106 = room_by_num["106"]
    req_106 = GuestRequest(
        room_id=r106.id,
        stay_id=r106.current_stay_id or "",
        channel="demo",
        original_message="Could we get more hangers later today and someone to check the AC?",
        status=GuestRequestStatus.NEEDS_REVIEW,
        review_reason=(
            "Contains unsupported maintenance request (AC check) and unspecified quantity/timing"
        ),
        extracted_payload={
            "tasks": [
                {
                    "type": TaskType.AMENITY_DELIVERY,
                    "description": "Deliver extra hangers",
                    "quantity": None,
                    "source_excerpt": "more hangers",
                }
            ],
            "notes": [],
            "needs_review": True,
            "review_reason": (
                "Contains unsupported maintenance request (AC check) "
                "and unspecified quantity/timing"
            ),
        },
        created_at=now_utc - timedelta(minutes=9),
        processed_at=now_utc - timedelta(minutes=9),
    )
    session.add(req_106)


def seed_if_empty(session: Session) -> bool:
    """Insert initial rooms and cleaners only if the database has no rooms yet."""
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(DEMO_RESET_LOCK_ID)))
    room_count = session.scalar(select(func.count(Room.id))) or 0
    if room_count > 0:
        return False
    _populate_seed_data(session)
    return True


def reset_and_seed(session: Session) -> None:
    """Serialize resets, lock all rooms in id order, clear mutable demo state, and re-seed."""
    # Serialize concurrent resets so PostgreSQL READ COMMITTED EPQ cannot skip newly inserted rows.
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(DEMO_RESET_LOCK_ID)))

    # Acquire row locks on all rooms deterministically so concurrent mutations serialize cleanly.
    session.scalars(select(Room).order_by(Room.id).with_for_update()).all()

    session.execute(delete(BookingEvent))
    session.execute(delete(GuestNote))
    session.execute(delete(Task))
    session.execute(delete(GuestRequest))
    session.execute(delete(Room))
    session.execute(delete(Cleaner))
    session.flush()

    _populate_seed_data(session)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or reset Butler housekeeping database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear all rows and re-seed initial demo data.",
    )
    args = parser.parse_args()

    with SessionLocal() as session:
        with session.begin():
            if args.reset:
                reset_and_seed(session)
                print("Database reset and seeded with rooms 101-110 and 4 cleaners.")
            else:
                seeded = seed_if_empty(session)
                if seeded:
                    print("Seeded rooms 101-110 and 4 cleaners.")
                else:
                    print("Rooms already exist; skipping seed.")


if __name__ == "__main__":
    main()
