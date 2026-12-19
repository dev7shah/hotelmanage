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
    estimated_turnover_minutes,
    infer_floor_from_room_number,
)

CLEANER_NAMES = [
    "Elena Rostova",
    "Mateo Silva",
    "Priya Nair",
    "Samira Chen",
    "Lucas Alvarez",
    "Nadia Okafor",
    "Liam O'Connor",
    "Hana Takahashi",
    "David Kim",
    "Sofia Rossi",
    "Tariq Hassan",
    "Chloe Bennett",
    "Marcus Johnson",
    "Ananya Patel",
    "Daniel Novak",
    "Fatima Zahra",
]

STANDARD_ROOM_TYPES = (
    "Standard Queen",
    "Twin Room",
    "Deluxe King",
    "Accessible King",
    "Junior Suite",
)

UPPER_FLOOR_ROOM_TYPES = (
    "Deluxe King",
    "Junior Suite",
    "Executive Suite",
    "Deluxe King",
    "Junior Suite",
)

SERVICE_TASKS_CATALOG: tuple[tuple[TaskType, str, int | None, int, bool], ...] = (
    (TaskType.AMENITY_DELIVERY, "Deliver extra bath towels", 2, 10, False),
    (TaskType.AMENITY_DELIVERY, "Deliver hypoallergenic pillows", 2, 10, False),
    (TaskType.STAYOVER_CLEANING, "Refresh linens and tidy suite", None, 25, True),
    (TaskType.AMENITY_DELIVERY, "Deliver extra coat hangers", 4, 10, False),
    (TaskType.OTHER_HOUSEKEEPING, "Set up baby crib before evening", None, 20, True),
    (TaskType.STAYOVER_CLEANING, "Vacuum living area and empty bins", None, 20, False),
    (TaskType.AMENITY_DELIVERY, "Deliver bottled still water", 4, 10, False),
    (TaskType.OTHER_HOUSEKEEPING, "Prepare evening turndown service", None, 15, True),
    (TaskType.AMENITY_DELIVERY, "Deliver extra bathrobes", 2, 12, False),
    (TaskType.STAYOVER_CLEANING, "Full stayover refresh and bathroom sanitize", None, 30, True),
)

PREFERENCE_NOTES_CATALOG: tuple[tuple[GuestNoteType, str, bool], ...] = (
    (GuestNoteType.PREFERENCE, "Allergic to feather pillows — synthetic only", False),
    (GuestNoteType.SKIP_CLEANING, "Skip routine cleaning today", True),
    (GuestNoteType.PREFERENCE, "Fragrance-free cleaning products requested", False),
    (GuestNoteType.GENERAL, "Night-shift guest — service after 14:00 only", True),
    (GuestNoteType.SKIP_CLEANING, "No housekeeping service for whole stay", False),
    (GuestNoteType.PREFERENCE, "Extra firm pillows preferred", False),
    (GuestNoteType.GENERAL, "Traveling with infant — knock softly", False),
)

REVIEW_REQUEST_EXAMPLES: tuple[tuple[str, str, list[dict], str], ...] = (
    (
        "Could we have 2-3 extra bath towels and someone to check the thermostat?",
        "Contains ambiguous quantity range (2-3) and unsupported maintenance request (thermostat)",
        [
            {
                "type": TaskType.AMENITY_DELIVERY,
                "description": "Deliver extra bath towels",
                "quantity": None,
                "source_excerpt": "extra bath towels",
            }
        ],
        "demo",
    ),
    (
        "Please bring the usual later this evening.",
        "Ambiguous request: unclear item and timing ('the usual later')",
        [],
        "web",
    ),
    (
        "Please deliver 14 extra towels for our family reunion.",
        "Requested quantity exceeds 10; staff confirmation required",
        [
            {
                "type": TaskType.AMENITY_DELIVERY,
                "description": "Deliver extra towels",
                "quantity": 14,
                "source_excerpt": "14 extra towels",
            }
        ],
        "web",
    ),
    (
        "Skip cleaning today, also please vacuum and clean the room right now.",
        "Contradictory cleaning and skip-cleaning instructions detected",
        [],
        "web",
    ),
    (
        "Can you send extra coffee pods and extend our checkout until 3pm?",
        "Contains unhandled or out-of-scope request: extend checkout until 3pm",
        [
            {
                "type": TaskType.AMENITY_DELIVERY,
                "description": "Deliver extra coffee pods",
                "quantity": None,
                "source_excerpt": "extra coffee pods",
            }
        ],
        "web",
    ),
)


def hotel_day_end_utc(reference_utc: datetime, tz_name: str) -> datetime:
    """Return the exclusive end of the hotel-local day in UTC."""
    tz = ZoneInfo(tz_name)
    next_day = reference_utc.astimezone(tz).date() + timedelta(days=1)
    end_local = datetime.combine(next_day, time.min, tzinfo=tz)
    return end_local.astimezone(UTC)


def _new_stay_id() -> str:
    return f"stay_{uuid.uuid4().hex[:12]}"


def _ensure_cleaners(session: Session) -> tuple[dict[str, Cleaner], int]:
    existing = {c.name: c for c in session.scalars(select(Cleaner)).all()}
    added = 0
    for name in CLEANER_NAMES:
        if name not in existing:
            cleaner = Cleaner(name=name)
            session.add(cleaner)
            existing[name] = cleaner
            added += 1
    if added:
        session.flush()
    return existing, added


def _build_floor_one_specs(
    today_check_in: datetime,
    tomorrow_check_in: datetime,
) -> list[tuple[str, int, str, RoomStatus, str | None, datetime | None]]:
    return [
        ("101", 1, "Deluxe King", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("102", 1, "Standard Queen", RoomStatus.READY, None, today_check_in),
        ("103", 1, "Twin Room", RoomStatus.DIRTY, None, today_check_in),
        ("104", 1, "Deluxe King", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("105", 1, "Junior Suite", RoomStatus.DIRTY, None, today_check_in),
        ("106", 1, "Standard Queen", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("107", 1, "Accessible King", RoomStatus.READY, None, tomorrow_check_in),
        ("108", 1, "Standard Queen", RoomStatus.DIRTY, None, tomorrow_check_in),
        ("109", 1, "Twin Room", RoomStatus.OCCUPIED, _new_stay_id(), None),
        ("110", 1, "Junior Suite", RoomStatus.READY, None, None),
    ]


def _upper_room_status(floor: int, unit: int, idx: int) -> RoomStatus:
    # Ensure Floor 4 has at least 5 dirty unassigned rooms for bulk assignment demos.
    if floor == 4 and unit in {1, 3, 5, 7, 9}:
        return RoomStatus.DIRTY
    if floor == 4 and unit in {2, 4, 6}:
        return RoomStatus.OCCUPIED
    if floor == 4 and unit in {8, 10}:
        return RoomStatus.READY

    bucket = (floor * 3 + unit * 7 + idx) % 20
    if bucket < 10:
        return RoomStatus.OCCUPIED
    if bucket < 15:
        return RoomStatus.DIRTY
    return RoomStatus.READY


def _upper_room_arrival(
    status: RoomStatus,
    floor: int,
    unit: int,
    now_utc: datetime,
    today_check_in: datetime,
    today_late_checkin: datetime,
    tomorrow_check_in: datetime,
    two_days_checkin: datetime,
) -> datetime | None:
    if status == RoomStatus.OCCUPIED:
        return None

    selector = (floor * 5 + unit) % 12
    if status == RoomStatus.DIRTY:
        if selector in {0, 1}:
            return now_utc - timedelta(minutes=35 + (floor % 4) * 15)
        if selector in {2, 3}:
            return now_utc + timedelta(minutes=25 + (unit % 3) * 12)
        if selector in {4, 5, 6, 7}:
            return today_check_in
        if selector == 8:
            return today_late_checkin
        if selector in {9, 10}:
            return tomorrow_check_in
        return None

    # Ready rooms
    if selector in {0, 1, 2, 3}:
        return today_check_in
    if selector in {4, 5}:
        return today_late_checkin
    if selector in {6, 7, 8}:
        return tomorrow_check_in
    if selector == 9:
        return two_days_checkin
    return None


def _populate_missing_hotel_data(session: Session) -> tuple[int, int]:
    """Idempotently ensure all 16 cleaners and 200 rooms exist without altering existing rows."""
    settings = get_settings()
    tz_name = settings.hotel_timezone
    now_utc = datetime.now(UTC)
    local_now = now_utc.astimezone(ZoneInfo(tz_name))

    def at_hotel_time(days: int, local_time: time) -> datetime:
        day = local_now.date() + timedelta(days=days)
        return datetime.combine(day, local_time, tzinfo=local_now.tzinfo).astimezone(UTC)

    today_start = at_hotel_time(0, time.min)
    today_check_in = at_hotel_time(0, settings.hotel_checkin_time)
    today_late_checkin = at_hotel_time(0, time(17, 30))
    tomorrow_check_in = at_hotel_time(1, settings.hotel_checkin_time)
    two_days_checkin = at_hotel_time(2, settings.hotel_checkin_time)

    cleaner_by_name, cleaners_added = _ensure_cleaners(session)
    ordered_cleaners = [cleaner_by_name[name] for name in CLEANER_NAMES]

    existing_rooms = {r.number: r for r in session.scalars(select(Room)).all()}
    desired_specs: list[tuple[str, int, str, RoomStatus, str | None, datetime | None]] = (
        _build_floor_one_specs(today_check_in, tomorrow_check_in)
    )

    for floor in range(2, 21):
        palette = UPPER_FLOOR_ROOM_TYPES if floor >= 16 else STANDARD_ROOM_TYPES
        for unit in range(1, 11):
            idx = (floor - 2) * 10 + (unit - 1)
            number = f"{floor}{unit:02d}"
            room_type = palette[(floor + unit) % len(palette)]
            status = _upper_room_status(floor, unit, idx)
            stay_id = _new_stay_id() if status == RoomStatus.OCCUPIED else None
            next_arrival = _upper_room_arrival(
                status,
                floor,
                unit,
                now_utc,
                today_check_in,
                today_late_checkin,
                tomorrow_check_in,
                two_days_checkin,
            )
            desired_specs.append((number, floor, room_type, status, stay_id, next_arrival))

    created_rooms: list[Room] = []
    for number, floor, room_type, status, stay_id, next_arrival_at in desired_specs:
        if number in existing_rooms:
            continue
        room = Room(
            number=number,
            floor=floor,
            room_type=room_type,
            status=status,
            current_stay_id=stay_id,
            next_arrival_at=next_arrival_at,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(room)
        created_rooms.append(room)

    if created_rooms:
        session.flush()

    created_by_num = {r.number: r for r in created_rooms}
    all_rooms_by_num = {**existing_rooms, **created_by_num}

    # Ensure every dirty room in the database has a pending turnover task.
    dirty_room_ids_with_turnover = set(
        session.scalars(
            select(Task.room_id).where(
                Task.type == TaskType.TURNOVER_CLEANING,
                Task.status == TaskStatus.PENDING,
            )
        ).all()
    )

    # Seed floor 1 sample tasks/requests/notes only when those rooms were newly created.
    if "103" in created_by_num and "103" in all_rooms_by_num:
        r103 = created_by_num["103"]
        session.add(
            Task(
                room_id=r103.id,
                stay_id=None,
                assigned_cleaner_id=None,
                type=TaskType.TURNOVER_CLEANING,
                description="Turnover cleaning",
                estimated_minutes=estimated_turnover_minutes(r103.room_type),
                status=TaskStatus.PENDING,
                created_at=now_utc - timedelta(minutes=18),
            )
        )
        dirty_room_ids_with_turnover.add(r103.id)

    if "105" in created_by_num:
        r105 = created_by_num["105"]
        session.add(
            Task(
                room_id=r105.id,
                stay_id=None,
                assigned_cleaner_id=cleaner_by_name["Mateo Silva"].id,
                type=TaskType.TURNOVER_CLEANING,
                description="Turnover cleaning",
                estimated_minutes=estimated_turnover_minutes(r105.room_type),
                status=TaskStatus.PENDING,
                created_at=now_utc - timedelta(minutes=12),
            )
        )
        dirty_room_ids_with_turnover.add(r105.id)

    if "108" in created_by_num:
        r108 = created_by_num["108"]
        session.add(
            Task(
                room_id=r108.id,
                stay_id=None,
                assigned_cleaner_id=cleaner_by_name["Priya Nair"].id,
                type=TaskType.TURNOVER_CLEANING,
                description="Turnover cleaning",
                estimated_minutes=estimated_turnover_minutes(r108.room_type),
                status=TaskStatus.PENDING,
                created_at=now_utc - timedelta(minutes=6),
            )
        )
        dirty_room_ids_with_turnover.add(r108.id)

    if "104" in created_by_num:
        r104 = created_by_num["104"]
        req_104_at = max(now_utc - timedelta(minutes=25), today_start)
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
                estimated_minutes=10,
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

    if "106" in created_by_num:
        r106 = created_by_num["106"]
        session.add(
            GuestRequest(
                room_id=r106.id,
                stay_id=r106.current_stay_id or "",
                channel="demo",
                original_message=(
                    "Could we get more hangers later today and someone to check the AC?"
                ),
                status=GuestRequestStatus.NEEDS_REVIEW,
                review_reason=(
                    "Contains unsupported maintenance request (AC check) "
                    "and unspecified quantity/timing"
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
        )

    # Seed turnover tasks, service work, completed tasks, preferences, and requests for floors 2..20
    service_idx = 0
    note_idx = 0
    review_idx = 0
    completed_idx = 0

    review_floors = {3, 7, 11, 15, 19}
    seeded_review_floors: set[int] = set()

    for room in created_rooms:
        if room.floor == 1:
            continue

        cleaner_slot = (room.floor * 3 + int(room.number[-2:])) % len(ordered_cleaners)
        assigned_cleaner = ordered_cleaners[cleaner_slot]

        if room.status == RoomStatus.DIRTY and room.id not in dirty_room_ids_with_turnover:
            # Leave Floor 4 unassigned so bulk assignment demo has >=5 unassigned Floor 4 tasks,
            # and keep ~35% of other dirty rooms unassigned.
            leave_unassigned = room.floor == 4 or (room.floor + int(room.number[-2:])) % 3 == 0
            age_minutes = 15 + ((room.floor * 17 + int(room.number[-2:]) * 13) % 210)
            session.add(
                Task(
                    room_id=room.id,
                    stay_id=None,
                    assigned_cleaner_id=None if leave_unassigned else assigned_cleaner.id,
                    type=TaskType.TURNOVER_CLEANING,
                    description="Turnover cleaning",
                    estimated_minutes=estimated_turnover_minutes(room.room_type),
                    status=TaskStatus.PENDING,
                    created_at=now_utc - timedelta(minutes=age_minutes),
                )
            )
            dirty_room_ids_with_turnover.add(room.id)
            continue

        if room.status == RoomStatus.READY and (room.floor + int(room.number[-2:])) % 3 == 0:
            # Seed morning completions on today's local hotel day without violating invariants.
            elapsed_today = max(now_utc - today_start, timedelta(seconds=10))
            frac = 0.2 + (completed_idx % 6) * 0.1
            completed_at = min(
                now_utc,
                today_start
                + timedelta(seconds=int(elapsed_today.total_seconds() * min(frac, 0.9))),
            )
            created_at = min(completed_at, max(today_start, completed_at - timedelta(minutes=35)))
            completed_cleaner = ordered_cleaners[
                (room.floor + completed_idx) % len(ordered_cleaners)
            ]
            session.add(
                Task(
                    room_id=room.id,
                    stay_id=None,
                    assigned_cleaner_id=completed_cleaner.id,
                    type=TaskType.TURNOVER_CLEANING,
                    description="Turnover cleaning",
                    estimated_minutes=estimated_turnover_minutes(room.room_type),
                    status=TaskStatus.COMPLETED,
                    created_at=created_at,
                    completed_at=completed_at,
                )
            )
            completed_idx += 1
            continue

        if room.status == RoomStatus.OCCUPIED and room.current_stay_id is not None:
            unit = int(room.number[-2:])
            selector = (room.floor * 7 + unit) % 10

            # Active service / stayover tasks on ~25% of upper-floor occupied rooms
            if selector in {1, 4, 7}:
                task_type, desc, qty, est_min, has_due = SERVICE_TASKS_CATALOG[
                    service_idx % len(SERVICE_TASKS_CATALOG)
                ]
                service_idx += 1
                due_at = (
                    now_utc + timedelta(minutes=45 + (service_idx % 4) * 30) if has_due else None
                )
                task_cleaner_id = None if service_idx % 3 == 0 else assigned_cleaner.id
                task_created = now_utc - timedelta(minutes=12 + (service_idx * 9) % 120)

                source_request_id: int | None = None
                if task_type != TaskType.STAYOVER_CLEANING:
                    req = GuestRequest(
                        room_id=room.id,
                        stay_id=room.current_stay_id,
                        channel="web",
                        original_message=f"Could we please get: {desc.lower()}?",
                        status=GuestRequestStatus.PROCESSED,
                        extracted_payload={
                            "tasks": [
                                {
                                    "type": task_type,
                                    "description": desc,
                                    "quantity": qty,
                                    "source_excerpt": desc.lower(),
                                }
                            ],
                            "notes": [],
                            "needs_review": False,
                            "review_reason": None,
                        },
                        created_at=task_created,
                        processed_at=task_created,
                    )
                    session.add(req)
                    session.flush()
                    source_request_id = req.id

                session.add(
                    Task(
                        room_id=room.id,
                        stay_id=room.current_stay_id,
                        assigned_cleaner_id=task_cleaner_id,
                        source_request_id=source_request_id,
                        type=task_type,
                        description=desc,
                        quantity=qty,
                        estimated_minutes=est_min,
                        due_at=due_at,
                        status=TaskStatus.PENDING,
                        created_at=task_created,
                    )
                )

                # Attach an explicit skip_cleaning note on select stayovers so staff see the alert.
                if task_type == TaskType.STAYOVER_CLEANING and service_idx % 2 == 0:
                    session.add(
                        GuestNote(
                            room_id=room.id,
                            stay_id=room.current_stay_id,
                            type=GuestNoteType.SKIP_CLEANING,
                            content="Skip routine cleaning today unless requested",
                            valid_until=hotel_day_end_utc(now_utc, tz_name),
                            created_at=task_created - timedelta(minutes=20),
                        )
                    )

            # Active guest preferences on additional occupied rooms
            if selector in {2, 6}:
                note_type, content, is_today = PREFERENCE_NOTES_CATALOG[
                    note_idx % len(PREFERENCE_NOTES_CATALOG)
                ]
                note_idx += 1
                session.add(
                    GuestNote(
                        room_id=room.id,
                        stay_id=room.current_stay_id,
                        type=note_type,
                        content=content,
                        valid_until=hotel_day_end_utc(now_utc, tz_name) if is_today else None,
                        created_at=now_utc - timedelta(minutes=25 + note_idx * 7),
                    )
                )

            # Seed a few needs_review inbox cases across distinct floors
            if (
                room.floor in review_floors
                and room.floor not in seeded_review_floors
                and review_idx < len(REVIEW_REQUEST_EXAMPLES)
            ):
                seeded_review_floors.add(room.floor)
                msg, reason, candidate_tasks, channel = REVIEW_REQUEST_EXAMPLES[review_idx]
                review_idx += 1
                req_time = now_utc - timedelta(minutes=5 + review_idx * 6)
                session.add(
                    GuestRequest(
                        room_id=room.id,
                        stay_id=room.current_stay_id,
                        channel=channel,
                        original_message=msg,
                        status=GuestRequestStatus.NEEDS_REVIEW,
                        review_reason=reason,
                        extracted_payload={
                            "tasks": candidate_tasks,
                            "notes": [],
                            "needs_review": True,
                            "review_reason": reason,
                        },
                        created_at=req_time,
                        processed_at=req_time,
                    )
                )

    # Safety invariant: backfill pending turnover tasks for pre-existing dirty rooms.
    for room in existing_rooms.values():
        if room.floor is None:
            room.floor = infer_floor_from_room_number(room.number)
        if room.status == RoomStatus.DIRTY and room.id not in dirty_room_ids_with_turnover:
            session.add(
                Task(
                    room_id=room.id,
                    stay_id=None,
                    assigned_cleaner_id=None,
                    type=TaskType.TURNOVER_CLEANING,
                    description="Turnover cleaning",
                    estimated_minutes=estimated_turnover_minutes(room.room_type),
                    status=TaskStatus.PENDING,
                    created_at=now_utc,
                )
            )
            dirty_room_ids_with_turnover.add(room.id)

    return len(created_rooms), cleaners_added


def seed_if_empty(session: Session) -> bool:
    """Idempotently ensure all 200 rooms and cleaners are seeded without modifying existing data."""
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(DEMO_RESET_LOCK_ID)))
    rooms_added, cleaners_added = _populate_missing_hotel_data(session)
    return (rooms_added + cleaners_added) > 0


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

    _populate_missing_hotel_data(session)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or reset Butler housekeeping database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear all rows and re-seed initial 200-room demo data.",
    )
    args = parser.parse_args()

    with SessionLocal() as session:
        with session.begin():
            if args.reset:
                reset_and_seed(session)
                print("Database reset and seeded with 200 rooms (20 floors) and 16 cleaners.")
            else:
                seeded = seed_if_empty(session)
                if seeded:
                    print("Seeded hotel to 200 rooms (20 floors) and 16 cleaners.")
                else:
                    print("All 200 rooms and cleaners already exist; skipping seed.")


if __name__ == "__main__":
    main()
