from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.errors import ConflictError, NotFoundError
from app.models import (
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
from app.schemas import (
    CleanerOut,
    GuestNoteOut,
    RoomDetailOut,
    RoomGuestRequestOut,
    RoomSummaryOut,
    TaskOut,
)


def task_to_schema(task: Task) -> TaskOut:
    return TaskOut(
        id=task.id,
        room_id=task.room_id,
        stay_id=task.stay_id,
        assigned_cleaner_id=task.assigned_cleaner_id,
        assigned_cleaner_name=task.assigned_cleaner.name if task.assigned_cleaner else None,
        source_request_id=task.source_request_id,
        type=TaskType(task.type),
        description=task.description,
        quantity=task.quantity,
        status=TaskStatus(task.status),
        created_at=task.created_at,
        completed_at=task.completed_at,
    )


def note_to_schema(note: GuestNote) -> GuestNoteOut:
    return GuestNoteOut(
        id=note.id,
        room_id=note.room_id,
        stay_id=note.stay_id,
        source_request_id=note.source_request_id,
        type=GuestNoteType(note.type),
        content=note.content,
        valid_until=note.valid_until,
        created_at=note.created_at,
    )


def _request_to_room_schema(req: GuestRequest) -> RoomGuestRequestOut:
    return RoomGuestRequestOut(
        id=req.id,
        stay_id=req.stay_id,
        original_message=req.original_message,
        status=GuestRequestStatus(req.status),
        review_reason=req.review_reason,
        created_at=req.created_at,
    )


def _is_note_active(note: GuestNote, room: Room, now_utc: datetime) -> bool:
    if room.status != RoomStatus.OCCUPIED or room.current_stay_id is None:
        return False
    if note.stay_id != room.current_stay_id:
        return False
    return note.valid_until is None or note.valid_until > now_utc


def _arrival_label(arrival: datetime, today: datetime) -> str | None:
    local_day = arrival.date()
    if local_day < today.date():
        return None
    if local_day == today.date():
        return f"Arriving today at {arrival:%H:%M}"
    if local_day == today.date() + timedelta(days=1):
        return f"Tomorrow at {arrival:%H:%M}"
    return f"{arrival:%b %d} at {arrival:%H:%M}"


def _hydrate_rooms(
    db: Session,
    rooms: list[Room],
    include_details: bool = False,
    *,
    now_utc: datetime | None = None,
) -> list[RoomSummaryOut] | list[RoomDetailOut]:
    if not rooms:
        return []

    now_utc = now_utc or datetime.now(UTC)
    hotel_tz: ZoneInfo = get_settings().hotel_tz
    hotel_now = now_utc.astimezone(hotel_tz)
    room_ids = [r.id for r in rooms]

    task_query = (
        select(Task)
        .options(selectinload(Task.assigned_cleaner))
        .where(Task.room_id.in_(room_ids))
        .order_by(Task.created_at.asc(), Task.id.asc())
    )
    if not include_details:
        task_query = task_query.where(Task.status == TaskStatus.PENDING)
    tasks = db.scalars(task_query).all()

    notes = db.scalars(
        select(GuestNote)
        .where(GuestNote.room_id.in_(room_ids))
        .order_by(GuestNote.created_at.asc(), GuestNote.id.asc())
    ).all()

    interrupted_cutoff = now_utc - timedelta(seconds=30)
    unresolved_rows = db.execute(
        select(GuestRequest.room_id, func.count(GuestRequest.id))
        .where(
            GuestRequest.room_id.in_(room_ids),
            or_(
                GuestRequest.status == GuestRequestStatus.NEEDS_REVIEW,
                and_(
                    GuestRequest.status == GuestRequestStatus.RECEIVED,
                    GuestRequest.created_at <= interrupted_cutoff,
                ),
            ),
        )
        .group_by(GuestRequest.room_id)
    ).all()
    unresolved_by_room = {room_id: count for room_id, count in unresolved_rows}

    requests_by_room: dict[int, list[GuestRequest]] = {rid: [] for rid in room_ids}
    if include_details:
        room_requests = db.scalars(
            select(GuestRequest)
            .where(GuestRequest.room_id.in_(room_ids))
            .order_by(GuestRequest.created_at.desc(), GuestRequest.id.desc())
        ).all()
        for req in room_requests:
            requests_by_room[req.room_id].append(req)

    tasks_by_room: dict[int, list[Task]] = {rid: [] for rid in room_ids}
    for task in tasks:
        tasks_by_room[task.room_id].append(task)

    notes_by_room: dict[int, list[GuestNote]] = {rid: [] for rid in room_ids}
    for note in notes:
        notes_by_room[note.room_id].append(note)

    results: list[RoomSummaryOut] | list[RoomDetailOut] = []
    for room in rooms:
        local_arrival = room.next_arrival_at.astimezone(hotel_tz) if room.next_arrival_at else None
        room_tasks = tasks_by_room[room.id]
        pending_task_models = [t for t in room_tasks if t.status == TaskStatus.PENDING]
        pending_tasks = [task_to_schema(t) for t in pending_task_models]

        active_turnover = next(
            (t for t in pending_task_models if t.type == TaskType.TURNOVER_CLEANING),
            None,
        )
        active_turnover_out = task_to_schema(active_turnover) if active_turnover else None
        assigned_cleaner = (
            CleanerOut.model_validate(active_turnover.assigned_cleaner)
            if active_turnover and active_turnover.assigned_cleaner
            else None
        )

        active_notes = [
            note_to_schema(n) for n in notes_by_room[room.id] if _is_note_active(n, room, now_utc)
        ]

        base_kwargs = {
            "id": room.id,
            "number": room.number,
            "room_type": room.room_type,
            "status": RoomStatus(room.status),
            "current_stay_id": room.current_stay_id,
            "next_arrival_at": room.next_arrival_at,
            "is_arriving_today": local_arrival is not None
            and local_arrival.date() == hotel_now.date(),
            "arrival_label": _arrival_label(local_arrival, hotel_now) if local_arrival else None,
            "updated_at": room.updated_at,
            "active_turnover_task": active_turnover_out,
            "assigned_cleaner": assigned_cleaner,
            "pending_tasks": pending_tasks,
            "pending_task_count": len(pending_tasks),
            "active_notes": active_notes,
            "unresolved_request_count": unresolved_by_room.get(room.id, 0),
        }
        if include_details:
            ordered_all = sorted(
                room_tasks,
                key=lambda t: (0 if t.status == TaskStatus.PENDING else 1, -t.id),
            )
            results.append(
                RoomDetailOut(
                    **base_kwargs,
                    tasks=[task_to_schema(t) for t in ordered_all],
                    guest_requests=[_request_to_room_schema(r) for r in requests_by_room[room.id]],
                )
            )
        else:
            results.append(RoomSummaryOut(**base_kwargs))

    return results


def list_rooms(
    db: Session, status: RoomStatus | None = None, *, now_utc: datetime | None = None
) -> list[RoomSummaryOut]:
    with db.begin():
        query = select(Room)
        if status is not None:
            query = query.where(Room.status == status)
        rooms = _hydrate_rooms(db, list(db.scalars(query).all()), now_utc=now_utc)
        last = datetime.max.replace(tzinfo=UTC)
        return sorted(
            rooms,
            key=lambda room: (
                not room.is_arriving_today,
                room.next_arrival_at if room.arrival_label and room.next_arrival_at else last,
                room.number,
            ),
        )


def get_room_detail(db: Session, room_id: int) -> RoomDetailOut:
    with db.begin():
        room = db.get(Room, room_id)
        if room is None:
            raise NotFoundError("ROOM_NOT_FOUND", f"Room {room_id} not found")
        return _hydrate_rooms(db, [room], include_details=True)[0]  # type: ignore[return-value]


def list_cleaners(db: Session) -> list[CleanerOut]:
    with db.begin():
        cleaners = db.scalars(select(Cleaner).order_by(Cleaner.name.asc())).all()
        return [CleanerOut.model_validate(c) for c in cleaners]


def turn_room_over(db: Session, room: Room, now_utc: datetime) -> None:
    """Move a locked occupied room to dirty and queue its turnover in the caller's transaction."""
    room.status = RoomStatus.DIRTY
    room.current_stay_id = None
    room.updated_at = now_utc
    db.execute(
        update(Task)
        .where(
            Task.room_id == room.id,
            Task.status == TaskStatus.PENDING,
            Task.type != TaskType.TURNOVER_CLEANING,
        )
        .values(status=TaskStatus.CANCELLED)
    )
    db.add(
        Task(
            room_id=room.id,
            type=TaskType.TURNOVER_CLEANING,
            description="Turnover cleaning",
            status=TaskStatus.PENDING,
            created_at=now_utc,
        )
    )


def checkout_room(db: Session, room_id: int, expected_stay_id: str | None = None) -> RoomSummaryOut:
    """Atomically transition an occupied room to dirty and create one turnover cleaning task."""
    with db.begin():
        room = db.scalar(select(Room).where(Room.id == room_id).with_for_update())
        if room is None:
            raise NotFoundError("ROOM_NOT_FOUND", f"Room {room_id} not found")

        if room.status != RoomStatus.OCCUPIED:
            raise ConflictError(
                "ROOM_NOT_OCCUPIED",
                f"Room {room.number} is currently {room.status} and cannot be checked out.",
            )
        if expected_stay_id is not None and room.current_stay_id != expected_stay_id:
            raise ConflictError(
                "STAY_CHANGED", "The guest stay changed. Refresh the room and retry."
            )

        turn_room_over(db, room, datetime.now(UTC))
        try:
            db.flush()
        except IntegrityError as exc:
            raise ConflictError(
                "TURNOVER_TASK_EXISTS",
                f"Room {room.number} already has an active turnover cleaning task.",
            ) from exc

        return _hydrate_rooms(db, [room], include_details=False)[0]  # type: ignore[return-value]
