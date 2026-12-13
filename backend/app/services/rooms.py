from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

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


def _hydrate_rooms(
    db: Session, rooms: list[Room], include_details: bool = False
) -> list[RoomSummaryOut] | list[RoomDetailOut]:
    if not rooms:
        return []

    now_utc = datetime.now(UTC)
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


def list_rooms(db: Session, status: RoomStatus | None = None) -> list[RoomSummaryOut]:
    with db.begin():
        query = select(Room).order_by(Room.number.asc())
        if status is not None:
            query = query.where(Room.status == status)
        rooms = db.scalars(query).all()
        return _hydrate_rooms(db, list(rooms), include_details=False)  # type: ignore[return-value]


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


def checkout_room(db: Session, room_id: int) -> RoomSummaryOut:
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

        now_utc = datetime.now(UTC)
        room.status = RoomStatus.DIRTY
        room.current_stay_id = None
        room.updated_at = now_utc

        # Cancel lingering stay-specific service tasks while preserving their historical rows
        db.execute(
            update(Task)
            .where(
                Task.room_id == room.id,
                Task.status == TaskStatus.PENDING,
                Task.type != TaskType.TURNOVER_CLEANING,
            )
            .values(status=TaskStatus.CANCELLED)
        )

        turnover_task = Task(
            room_id=room.id,
            stay_id=None,
            assigned_cleaner_id=None,
            type=TaskType.TURNOVER_CLEANING,
            description="Turnover cleaning",
            quantity=None,
            status=TaskStatus.PENDING,
            created_at=now_utc,
        )
        db.add(turnover_task)
        try:
            db.flush()
        except IntegrityError as exc:
            raise ConflictError(
                "TURNOVER_TASK_EXISTS",
                f"Room {room.number} already has an active turnover cleaning task.",
            ) from exc

        return _hydrate_rooms(db, [room], include_details=False)[0]  # type: ignore[return-value]
