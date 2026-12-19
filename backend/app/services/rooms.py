from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, exists, func, or_, select, update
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
    estimated_turnover_minutes,
)
from app.schemas import (
    CleanerOut,
    FloorSummaryOut,
    GuestNoteOut,
    HotelOverviewOut,
    PriorityLevel,
    RoomBoardOut,
    RoomDetailOut,
    RoomGuestRequestOut,
    RoomListItemOut,
    RoomListPageOut,
    RoomSummaryOut,
    RoomTileOut,
    TaskOut,
)


def hotel_day_bounds_utc(now_utc: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    local_date = now_utc.astimezone(tz).date()
    start_utc = datetime.combine(local_date, time.min, tzinfo=tz).astimezone(UTC)
    end_utc = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    return start_utc, end_utc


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
        estimated_minutes=task.estimated_minutes,
        due_at=task.due_at,
        status=TaskStatus(task.status),
        created_at=task.created_at,
        completed_at=task.completed_at,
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


def _arrival_label(arrival: datetime, today: datetime) -> str | None:
    local_day = arrival.date()
    if local_day < today.date():
        return None
    if local_day == today.date():
        return f"Check-in today at {arrival:%H:%M}"
    if local_day == today.date() + timedelta(days=1):
        return f"Check-in tomorrow at {arrival:%H:%M}"
    return f"Check-in {arrival:%b %d} at {arrival:%H:%M}"


def _compute_room_priority(
    status: RoomStatus,
    next_arrival_at: datetime | None,
    is_arriving_today: bool,
    pending_task_count: int,
    unresolved_request_count: int,
    now_utc: datetime,
) -> tuple[int, PriorityLevel, str, bool, bool]:
    is_dirty = status == RoomStatus.DIRTY
    is_overdue = is_dirty and next_arrival_at is not None and next_arrival_at <= now_utc
    is_due_soon = (
        is_dirty
        and next_arrival_at is not None
        and now_utc < next_arrival_at <= now_utc + timedelta(hours=1)
    )
    if is_overdue:
        return 1, "urgent", "Prep overdue", True, False
    if is_due_soon:
        return 2, "urgent", "Arrival <1h", False, True
    if is_dirty and is_arriving_today:
        return 3, "high", "Arrival today", False, False
    if status == RoomStatus.OCCUPIED and (pending_task_count > 0 or unresolved_request_count > 0):
        return 4, "high", "Guest work open", False, False
    if is_dirty:
        return 5, "normal", "Dirty turnover", False, False
    if status == RoomStatus.READY and is_arriving_today:
        return 6, "normal", "Arriving today", False, False
    return 7, "low", "Routine", False, False


def _hydrate_rooms(
    db: Session,
    rooms: list[Room],
    include_details: bool = False,
    *,
    now_utc: datetime | None = None,
    tasks_limit: int = 50,
    tasks_offset: int = 0,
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
    tasks = list(db.scalars(task_query.where(Task.status == TaskStatus.PENDING)))
    tasks_total = len(tasks)
    if include_details and len(room_ids) == 1:
        history_total = (
            db.scalar(
                select(func.count(Task.id)).where(
                    Task.room_id == room_ids[0],
                    Task.status != TaskStatus.PENDING,
                )
            )
            or 0
        )
        tasks_total += history_total
        recent_tasks = (
            task_query.where(Task.status != TaskStatus.PENDING)
            .order_by(None)
            .order_by(Task.id.desc())
            .limit(tasks_limit)
            .offset(tasks_offset)
        )
        tasks.extend(db.scalars(recent_tasks))

    notes = db.scalars(
        select(GuestNote)
        .join(Room, GuestNote.room_id == Room.id)
        .where(
            GuestNote.room_id.in_(room_ids),
            Room.status == RoomStatus.OCCUPIED,
            Room.current_stay_id == GuestNote.stay_id,
            or_(GuestNote.valid_until.is_(None), GuestNote.valid_until > now_utc),
        )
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
            .limit(25)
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

        active_notes = [GuestNoteOut.model_validate(note) for note in notes_by_room[room.id]]

        base_kwargs = {
            "id": room.id,
            "number": room.number,
            "floor": room.floor,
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
                    tasks_total=tasks_total,
                    guest_requests=[_request_to_room_schema(r) for r in requests_by_room[room.id]],
                )
            )
        else:
            results.append(RoomSummaryOut(**base_kwargs))

    return results


def _apply_room_filters(
    query,
    *,
    now_utc: datetime,
    today_start: datetime,
    today_end: datetime,
    search: str | None = None,
    floor: int | None = None,
    status: RoomStatus | None = None,
    cleaner_id: int | None = None,
    unassigned: bool = False,
    arriving_today: bool = False,
    overdue: bool = False,
    has_pending_requests: bool = False,
):
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.where(or_(Room.number.ilike(term), Room.room_type.ilike(term)))
    if floor is not None:
        query = query.where(Room.floor == floor)
    if status is not None:
        query = query.where(Room.status == status)
    if arriving_today:
        query = query.where(
            Room.next_arrival_at.is_not(None),
            Room.next_arrival_at >= today_start,
            Room.next_arrival_at < today_end,
        )
    if overdue:
        query = query.where(
            Room.status == RoomStatus.DIRTY,
            Room.next_arrival_at.is_not(None),
            Room.next_arrival_at <= now_utc,
        )
    if cleaner_id is not None:
        query = query.where(
            exists(
                select(Task.id).where(
                    Task.room_id == Room.id,
                    Task.status == TaskStatus.PENDING,
                    Task.assigned_cleaner_id == cleaner_id,
                )
            )
        )
    if unassigned:
        query = query.where(
            exists(
                select(Task.id).where(
                    Task.room_id == Room.id,
                    Task.status == TaskStatus.PENDING,
                    Task.assigned_cleaner_id.is_(None),
                )
            )
        )
    if has_pending_requests:
        interrupted_cutoff = now_utc - timedelta(seconds=30)
        has_service_task = exists(
            select(Task.id).where(
                Task.room_id == Room.id,
                Task.status == TaskStatus.PENDING,
                Task.type != TaskType.TURNOVER_CLEANING,
            )
        )
        has_unresolved_req = exists(
            select(GuestRequest.id).where(
                GuestRequest.room_id == Room.id,
                or_(
                    GuestRequest.status == GuestRequestStatus.NEEDS_REVIEW,
                    and_(
                        GuestRequest.status == GuestRequestStatus.RECEIVED,
                        GuestRequest.created_at <= interrupted_cutoff,
                    ),
                ),
            )
        )
        query = query.where(or_(has_service_task, has_unresolved_req))
    return query


def _hydrate_room_tiles(
    db: Session,
    rooms: list[Room],
    *,
    now_utc: datetime,
) -> tuple[list[RoomTileOut], list[tuple[int, str]]]:
    if not rooms:
        return [], []

    hotel_tz: ZoneInfo = get_settings().hotel_tz
    hotel_now = now_utc.astimezone(hotel_tz)
    room_ids = [r.id for r in rooms]

    pending_task_rows = db.execute(
        select(
            Task.id,
            Task.room_id,
            Task.type,
            Task.assigned_cleaner_id,
            Cleaner.name,
            Task.created_at,
        )
        .outerjoin(Cleaner, Task.assigned_cleaner_id == Cleaner.id)
        .where(Task.room_id.in_(room_ids), Task.status == TaskStatus.PENDING)
        .order_by(Task.created_at.asc(), Task.id.asc())
    ).all()

    turnover_by_room: dict[int, tuple[int, int | None, str | None, datetime]] = {}
    pending_counts: dict[int, int] = {}
    service_counts: dict[int, int] = {}
    unassigned_pending_rooms: set[int] = set()
    fallback_cleaner: dict[int, tuple[int, str]] = {}

    for task_id, room_id, task_type, cleaner_id, cleaner_name, created_at in pending_task_rows:
        pending_counts[room_id] = pending_counts.get(room_id, 0) + 1
        if cleaner_id is None:
            unassigned_pending_rooms.add(room_id)
        elif room_id not in fallback_cleaner and cleaner_name is not None:
            fallback_cleaner[room_id] = (cleaner_id, cleaner_name)

        if task_type == TaskType.TURNOVER_CLEANING:
            turnover_by_room[room_id] = (task_id, cleaner_id, cleaner_name, created_at)
        else:
            service_counts[room_id] = service_counts.get(room_id, 0) + 1

    note_rows = db.execute(
        select(GuestNote.room_id, GuestNote.type, func.count(GuestNote.id))
        .join(Room, GuestNote.room_id == Room.id)
        .where(
            GuestNote.room_id.in_(room_ids),
            Room.status == RoomStatus.OCCUPIED,
            Room.current_stay_id == GuestNote.stay_id,
            or_(GuestNote.valid_until.is_(None), GuestNote.valid_until > now_utc),
        )
        .group_by(GuestNote.room_id, GuestNote.type)
    ).all()
    pref_rooms: set[int] = set()
    skip_rooms: set[int] = set()
    for room_id, note_type, _count in note_rows:
        pref_rooms.add(room_id)
        if note_type == GuestNoteType.SKIP_CLEANING:
            skip_rooms.add(room_id)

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

    tiles: list[RoomTileOut] = []
    priorities: list[tuple[int, str]] = []

    for room in rooms:
        status = RoomStatus(room.status)
        local_arrival = room.next_arrival_at.astimezone(hotel_tz) if room.next_arrival_at else None
        is_arriving_today = local_arrival is not None and local_arrival.date() == hotel_now.date()
        arrival_label = _arrival_label(local_arrival, hotel_now) if local_arrival else None

        turnover = turnover_by_room.get(room.id)
        if turnover is not None:
            turnover_id, cleaner_id, cleaner_name, turnover_created_at = turnover
        else:
            turnover_id, turnover_created_at = None, None
            cleaner_id, cleaner_name = fallback_cleaner.get(room.id, (None, None))

        pending_count = pending_counts.get(room.id, 0)
        service_count = service_counts.get(room.id, 0)
        unresolved_count = unresolved_by_room.get(room.id, 0)
        has_unassigned_cleaning = (
            status == RoomStatus.DIRTY and (turnover is None or turnover[1] is None)
        ) or (room.id in unassigned_pending_rooms)

        rank, tier, reason, is_overdue, is_due_soon = _compute_room_priority(
            status=status,
            next_arrival_at=room.next_arrival_at,
            is_arriving_today=is_arriving_today,
            pending_task_count=pending_count,
            unresolved_request_count=unresolved_count,
            now_utc=now_utc,
        )
        priorities.append((rank, reason))
        tiles.append(
            RoomTileOut(
                id=room.id,
                number=room.number,
                floor=room.floor,
                room_type=room.room_type,
                status=status,
                current_stay_id=room.current_stay_id,
                next_arrival_at=room.next_arrival_at,
                is_arriving_today=is_arriving_today,
                arrival_label=arrival_label,
                assigned_cleaner_id=cleaner_id,
                assigned_cleaner_name=cleaner_name,
                turnover_task_id=turnover_id,
                turnover_created_at=turnover_created_at,
                pending_task_count=pending_count,
                service_task_count=service_count,
                has_unassigned_cleaning=has_unassigned_cleaning,
                has_pending_guest_request=service_count > 0 or unresolved_count > 0,
                unresolved_request_count=unresolved_count,
                has_guest_preferences=room.id in pref_rooms,
                has_skip_cleaning=room.id in skip_rooms,
                is_overdue=is_overdue,
                is_due_soon=is_due_soon,
                priority_tier=tier,
            )
        )

    return tiles, priorities


def _floor_summaries_from_tiles(tiles: list[RoomTileOut]) -> list[FloorSummaryOut]:
    by_floor: dict[int, FloorSummaryOut] = {}
    for tile in tiles:
        summary = by_floor.get(tile.floor)
        if summary is None:
            summary = FloorSummaryOut(
                floor=tile.floor,
                total=0,
                occupied=0,
                dirty=0,
                ready=0,
                overdue=0,
                unassigned_dirty=0,
                arrivals_today=0,
                pending_tasks=0,
            )
            by_floor[tile.floor] = summary
        summary.total += 1
        if tile.status == RoomStatus.OCCUPIED:
            summary.occupied += 1
        elif tile.status == RoomStatus.DIRTY:
            summary.dirty += 1
            if tile.has_unassigned_cleaning:
                summary.unassigned_dirty += 1
        else:
            summary.ready += 1
        if tile.is_overdue:
            summary.overdue += 1
        if tile.is_arriving_today:
            summary.arrivals_today += 1
        summary.pending_tasks += tile.pending_task_count
    return [by_floor[f] for f in sorted(by_floor)]


def get_hotel_overview(db: Session, *, now_utc: datetime | None = None) -> HotelOverviewOut:
    now_utc = now_utc or datetime.now(UTC)
    hotel_tz: ZoneInfo = get_settings().hotel_tz
    today_start, today_end = hotel_day_bounds_utc(now_utc, hotel_tz)

    with db.begin():
        room_rows = db.execute(
            select(
                Room.floor,
                func.count(Room.id).label("total"),
                func.count(Room.id).filter(Room.status == RoomStatus.OCCUPIED).label("occupied"),
                func.count(Room.id).filter(Room.status == RoomStatus.DIRTY).label("dirty"),
                func.count(Room.id).filter(Room.status == RoomStatus.READY).label("ready"),
                func.count(Room.id)
                .filter(
                    Room.status == RoomStatus.DIRTY,
                    Room.next_arrival_at.is_not(None),
                    Room.next_arrival_at <= now_utc,
                )
                .label("overdue"),
                func.count(Room.id)
                .filter(
                    Room.next_arrival_at.is_not(None),
                    Room.next_arrival_at >= today_start,
                    Room.next_arrival_at < today_end,
                )
                .label("arrivals_today"),
            )
            .group_by(Room.floor)
            .order_by(Room.floor.asc())
        ).all()

        task_rows = db.execute(
            select(
                Room.floor,
                func.count(Task.id).label("pending_tasks"),
                func.count(Task.id)
                .filter(
                    Room.status == RoomStatus.DIRTY,
                    Task.type == TaskType.TURNOVER_CLEANING,
                    Task.assigned_cleaner_id.is_(None),
                )
                .label("unassigned_dirty"),
            )
            .join(Room, Task.room_id == Room.id)
            .where(Task.status == TaskStatus.PENDING)
            .group_by(Room.floor)
        ).all()
        task_by_floor = {row.floor: (row.pending_tasks, row.unassigned_dirty) for row in task_rows}

        interrupted_cutoff = now_utc - timedelta(seconds=30)
        unresolved_requests = (
            db.scalar(
                select(func.count(GuestRequest.id)).where(
                    or_(
                        GuestRequest.status == GuestRequestStatus.NEEDS_REVIEW,
                        and_(
                            GuestRequest.status == GuestRequestStatus.RECEIVED,
                            GuestRequest.created_at <= interrupted_cutoff,
                        ),
                    )
                )
            )
            or 0
        )

        floors: list[FloorSummaryOut] = []
        total_rooms = 0
        occupied_rooms = 0
        dirty_rooms = 0
        ready_rooms = 0
        arrivals_today = 0
        overdue_rooms = 0
        unassigned_dirty_rooms = 0
        pending_tasks = 0

        for row in room_rows:
            floor_pending, floor_unassigned = task_by_floor.get(row.floor, (0, 0))
            floor_summary = FloorSummaryOut(
                floor=row.floor,
                total=row.total,
                occupied=row.occupied,
                dirty=row.dirty,
                ready=row.ready,
                overdue=row.overdue,
                unassigned_dirty=floor_unassigned,
                arrivals_today=row.arrivals_today,
                pending_tasks=floor_pending,
            )
            floors.append(floor_summary)
            total_rooms += row.total
            occupied_rooms += row.occupied
            dirty_rooms += row.dirty
            ready_rooms += row.ready
            arrivals_today += row.arrivals_today
            overdue_rooms += row.overdue
            unassigned_dirty_rooms += floor_unassigned
            pending_tasks += floor_pending

        return HotelOverviewOut(
            total_rooms=total_rooms,
            occupied_rooms=occupied_rooms,
            dirty_rooms=dirty_rooms,
            ready_rooms=ready_rooms,
            arrivals_today=arrivals_today,
            overdue_rooms=overdue_rooms,
            unassigned_dirty_rooms=unassigned_dirty_rooms,
            pending_tasks=pending_tasks,
            unresolved_requests=unresolved_requests,
            floors=floors,
        )


def get_rooms_board(
    db: Session,
    *,
    now_utc: datetime | None = None,
    search: str | None = None,
    floor: int | None = None,
    status: RoomStatus | None = None,
    cleaner_id: int | None = None,
    unassigned: bool = False,
    arriving_today: bool = False,
    overdue: bool = False,
    has_pending_requests: bool = False,
) -> RoomBoardOut:
    now_utc = now_utc or datetime.now(UTC)
    hotel_tz: ZoneInfo = get_settings().hotel_tz
    today_start, today_end = hotel_day_bounds_utc(now_utc, hotel_tz)

    with db.begin():
        query = _apply_room_filters(
            select(Room),
            now_utc=now_utc,
            today_start=today_start,
            today_end=today_end,
            search=search,
            floor=floor,
            status=status,
            cleaner_id=cleaner_id,
            unassigned=unassigned,
            arriving_today=arriving_today,
            overdue=overdue,
            has_pending_requests=has_pending_requests,
        ).order_by(Room.floor.asc(), Room.number.asc())

        matched = list(db.scalars(query).all())
        tiles, _ = _hydrate_room_tiles(db, matched, now_utc=now_utc)
        floors = _floor_summaries_from_tiles(tiles)
        return RoomBoardOut(rooms=tiles, total=len(tiles), floors=floors)


def list_rooms_paginated(
    db: Session,
    *,
    now_utc: datetime | None = None,
    search: str | None = None,
    floor: int | None = None,
    status: RoomStatus | None = None,
    cleaner_id: int | None = None,
    unassigned: bool = False,
    arriving_today: bool = False,
    overdue: bool = False,
    has_pending_requests: bool = False,
    sort: str = "priority",
    limit: int = 25,
    offset: int = 0,
) -> RoomListPageOut:
    now_utc = now_utc or datetime.now(UTC)
    hotel_tz: ZoneInfo = get_settings().hotel_tz
    today_start, today_end = hotel_day_bounds_utc(now_utc, hotel_tz)

    with db.begin():
        filtered = _apply_room_filters(
            select(Room),
            now_utc=now_utc,
            today_start=today_start,
            today_end=today_end,
            search=search,
            floor=floor,
            status=status,
            cleaner_id=cleaner_id,
            unassigned=unassigned,
            arriving_today=arriving_today,
            overdue=overdue,
            has_pending_requests=has_pending_requests,
        )

        total = db.scalar(select(func.count()).select_from(filtered.subquery())) or 0

        if sort == "room_asc":
            ordered = filtered.order_by(Room.floor.asc(), Room.number.asc())
        elif sort == "floor_asc":
            ordered = filtered.order_by(Room.floor.asc(), Room.number.asc())
        elif sort == "status":
            status_order = case(
                (Room.status == RoomStatus.DIRTY, 1),
                (Room.status == RoomStatus.OCCUPIED, 2),
                else_=3,
            )
            ordered = filtered.order_by(
                status_order.asc(),
                Room.next_arrival_at.asc().nulls_last(),
                Room.floor.asc(),
                Room.number.asc(),
            )
        elif sort == "arrival_asc":
            ordered = filtered.order_by(
                Room.next_arrival_at.asc().nulls_last(),
                Room.floor.asc(),
                Room.number.asc(),
            )
        else:
            # Deterministic SQL priority order matching _compute_room_priority
            soon_cutoff = now_utc + timedelta(hours=1)
            has_open_work = exists(
                select(Task.id).where(
                    Task.room_id == Room.id,
                    Task.status == TaskStatus.PENDING,
                )
            )
            interrupted_cutoff = now_utc - timedelta(seconds=30)
            has_open_req = exists(
                select(GuestRequest.id).where(
                    GuestRequest.room_id == Room.id,
                    or_(
                        GuestRequest.status == GuestRequestStatus.NEEDS_REVIEW,
                        and_(
                            GuestRequest.status == GuestRequestStatus.RECEIVED,
                            GuestRequest.created_at <= interrupted_cutoff,
                        ),
                    ),
                )
            )
            priority_expr = case(
                (
                    and_(
                        Room.status == RoomStatus.DIRTY,
                        Room.next_arrival_at.is_not(None),
                        Room.next_arrival_at <= now_utc,
                    ),
                    1,
                ),
                (
                    and_(
                        Room.status == RoomStatus.DIRTY,
                        Room.next_arrival_at.is_not(None),
                        Room.next_arrival_at <= soon_cutoff,
                    ),
                    2,
                ),
                (
                    and_(
                        Room.status == RoomStatus.DIRTY,
                        Room.next_arrival_at.is_not(None),
                        Room.next_arrival_at >= today_start,
                        Room.next_arrival_at < today_end,
                    ),
                    3,
                ),
                (
                    and_(
                        Room.status == RoomStatus.OCCUPIED,
                        or_(has_open_work, has_open_req),
                    ),
                    4,
                ),
                (Room.status == RoomStatus.DIRTY, 5),
                (
                    and_(
                        Room.status == RoomStatus.READY,
                        Room.next_arrival_at.is_not(None),
                        Room.next_arrival_at >= today_start,
                        Room.next_arrival_at < today_end,
                    ),
                    6,
                ),
                else_=7,
            )
            ordered = filtered.order_by(
                priority_expr.asc(),
                Room.next_arrival_at.asc().nulls_last(),
                Room.floor.asc(),
                Room.number.asc(),
            )

        page_rooms = list(db.scalars(ordered.limit(limit).offset(offset)).all())
        tiles, priorities = _hydrate_room_tiles(db, page_rooms, now_utc=now_utc)
        items = [
            RoomListItemOut(
                **tile.model_dump(),
                priority_rank=rank,
                priority_reason=reason,
            )
            for tile, (rank, reason) in zip(tiles, priorities, strict=True)
        ]
        return RoomListPageOut(items=items, total=total, limit=limit, offset=offset)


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
                room.floor,
                room.number,
            ),
        )


def get_room_detail(
    db: Session,
    room_id: int,
    *,
    now_utc: datetime | None = None,
    tasks_limit: int = 50,
    tasks_offset: int = 0,
) -> RoomDetailOut:
    with db.begin():
        room = db.get(Room, room_id)
        if room is None:
            raise NotFoundError("ROOM_NOT_FOUND", f"Room {room_id} not found")
        return _hydrate_rooms(
            db,
            [room],
            include_details=True,
            now_utc=now_utc,
            tasks_limit=tasks_limit,
            tasks_offset=tasks_offset,
        )[0]  # type: ignore[return-value]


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
            estimated_minutes=estimated_turnover_minutes(room.room_type),
            status=TaskStatus.PENDING,
            created_at=now_utc,
        )
    )


def checkout_room(db: Session, room_id: int, expected_stay_id: str) -> RoomSummaryOut:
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
        if room.current_stay_id != expected_stay_id:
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
