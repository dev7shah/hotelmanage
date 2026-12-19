from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.errors import ConflictError, NotFoundError
from app.models import (
    Cleaner,
    GuestNote,
    GuestNoteType,
    Room,
    RoomStatus,
    Task,
    TaskStatus,
    TaskType,
)
from app.schemas import (
    BulkTaskAssignOut,
    CleanerOut,
    CleanerWorkloadItemOut,
    CleanerWorkloadOut,
    GuestNoteOut,
    PriorityLevel,
    TaskBoardItemOut,
    TaskCompleteOut,
    TaskOut,
    TaskPageOut,
    TaskSummaryOut,
    UnassignedWorkloadOut,
)
from app.services.rooms import hotel_day_bounds_utc, task_to_schema


def _task_priority_case(now_utc: datetime, today_start: datetime, today_end: datetime):
    soon_cutoff = now_utc + timedelta(hours=1)
    is_pending = Task.status == TaskStatus.PENDING
    is_dirty_turnover = and_(
        Task.type == TaskType.TURNOVER_CLEANING,
        Room.status == RoomStatus.DIRTY,
    )
    return case(
        (
            and_(
                is_pending,
                or_(
                    and_(
                        is_dirty_turnover,
                        Room.next_arrival_at.is_not(None),
                        Room.next_arrival_at <= now_utc,
                    ),
                    and_(Task.due_at.is_not(None), Task.due_at <= now_utc),
                ),
            ),
            1,
        ),
        (
            and_(
                is_pending,
                or_(
                    and_(
                        is_dirty_turnover,
                        Room.next_arrival_at.is_not(None),
                        Room.next_arrival_at <= soon_cutoff,
                    ),
                    and_(Task.due_at.is_not(None), Task.due_at <= soon_cutoff),
                ),
            ),
            2,
        ),
        (
            and_(
                is_pending,
                Task.type.in_([TaskType.AMENITY_DELIVERY, TaskType.OTHER_HOUSEKEEPING]),
            ),
            3,
        ),
        (
            and_(
                is_pending,
                Task.type == TaskType.TURNOVER_CLEANING,
                Room.next_arrival_at.is_not(None),
                Room.next_arrival_at >= today_start,
                Room.next_arrival_at < today_end,
            ),
            4,
        ),
        (
            and_(
                is_pending,
                or_(Task.type == TaskType.STAYOVER_CLEANING, Room.next_arrival_at.is_not(None)),
            ),
            5,
        ),
        (is_pending, 6),
        else_=7,
    )


def _describe_task_priority(
    task: Task,
    room: Room,
    now_utc: datetime,
    today_start: datetime,
    today_end: datetime,
) -> tuple[int, PriorityLevel, str, datetime | None]:
    is_turnover = task.type == TaskType.TURNOVER_CLEANING
    arrival_deadline = room.next_arrival_at if is_turnover else task.due_at

    if task.status != TaskStatus.PENDING:
        label = "Completed" if task.status == TaskStatus.COMPLETED else "Cancelled"
        return 7, "low", label, arrival_deadline

    soon_cutoff = now_utc + timedelta(hours=1)
    is_dirty_turnover = is_turnover and room.status == RoomStatus.DIRTY

    if (
        is_dirty_turnover and room.next_arrival_at is not None and room.next_arrival_at <= now_utc
    ) or (task.due_at is not None and task.due_at <= now_utc):
        return 1, "urgent", "Prep overdue" if is_turnover else "Deadline overdue", arrival_deadline

    if (
        is_dirty_turnover
        and room.next_arrival_at is not None
        and room.next_arrival_at <= soon_cutoff
    ) or (task.due_at is not None and task.due_at <= soon_cutoff):
        return 2, "urgent", "Arrival <1h" if is_turnover else "Due <1h", arrival_deadline

    if task.type in (TaskType.AMENITY_DELIVERY, TaskType.OTHER_HOUSEKEEPING):
        return 3, "high", "Guest request", arrival_deadline

    if (
        is_turnover
        and room.next_arrival_at is not None
        and today_start <= room.next_arrival_at < today_end
    ):
        return 4, "high", "Arriving today", arrival_deadline

    if task.type == TaskType.STAYOVER_CLEANING:
        return 5, "normal", "Stayover cleaning", arrival_deadline

    if room.next_arrival_at is not None:
        return 5, "normal", "Upcoming arrival", arrival_deadline

    return 6, "low", "Routine turnover", arrival_deadline


def list_tasks(
    db: Session,
    *,
    status: str | None = "pending",
    task_type: TaskType | None = None,
    floor: int | None = None,
    cleaner_id: int | None = None,
    unassigned: bool = False,
    priority: PriorityLevel | None = None,
    search: str | None = None,
    sort: str = "priority",
    now_utc: datetime | None = None,
    limit: int = 25,
    offset: int = 0,
) -> TaskPageOut:
    now_utc = now_utc or datetime.now(UTC)
    hotel_tz = get_settings().hotel_tz
    today_start, today_end = hotel_day_bounds_utc(now_utc, hotel_tz)
    priority_expr = _task_priority_case(now_utc, today_start, today_end)
    deadline_expr = case(
        (Task.type == TaskType.TURNOVER_CLEANING, Room.next_arrival_at),
        else_=Task.due_at,
    )

    with db.begin():
        summary_row = db.execute(
            select(
                func.count(Task.id)
                .filter(Task.status == TaskStatus.PENDING)
                .label("total_pending"),
                func.count(Task.id)
                .filter(Task.status == TaskStatus.PENDING, Task.assigned_cleaner_id.is_(None))
                .label("unassigned"),
                func.count(Task.id)
                .filter(Task.status == TaskStatus.PENDING, Task.assigned_cleaner_id.is_not(None))
                .label("assigned"),
                func.count(Task.id)
                .filter(
                    Task.status == TaskStatus.COMPLETED,
                    Task.completed_at.is_not(None),
                    Task.completed_at >= today_start,
                    Task.completed_at < today_end,
                )
                .label("completed_today"),
                func.count(Task.id).filter(priority_expr.in_((1, 2))).label("urgent"),
            )
            .select_from(Task)
            .join(Room, Task.room_id == Room.id)
        ).one()

        summary = TaskSummaryOut(
            total_pending=summary_row.total_pending or 0,
            unassigned=summary_row.unassigned or 0,
            assigned=summary_row.assigned or 0,
            completed_today=summary_row.completed_today or 0,
            urgent=summary_row.urgent or 0,
        )

        conditions = []
        if status and status != "all":
            conditions.append(Task.status == status)
        if task_type is not None:
            conditions.append(Task.type == task_type)
        if floor is not None:
            conditions.append(Room.floor == floor)
        if cleaner_id is not None:
            conditions.append(Task.assigned_cleaner_id == cleaner_id)
        if unassigned:
            conditions.append(Task.assigned_cleaner_id.is_(None))
        if priority is not None:
            tier_ranks = {
                "urgent": (1, 2),
                "high": (3, 4),
                "normal": (5,),
                "low": (6, 7),
            }[priority]
            conditions.append(priority_expr.in_(tier_ranks))
        if search and search.strip():
            term = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Room.number.ilike(term),
                    Task.description.ilike(term),
                    Room.room_type.ilike(term),
                )
            )

        count_stmt = (
            select(func.count(Task.id)).select_from(Task).join(Room, Task.room_id == Room.id)
        )
        if conditions:
            count_stmt = count_stmt.where(*conditions)
        total = db.scalar(count_stmt) or 0

        query = (
            select(Task, Room)
            .join(Room, Task.room_id == Room.id)
            .options(selectinload(Task.assigned_cleaner))
        )
        if conditions:
            query = query.where(*conditions)

        if sort == "created_asc":
            query = query.order_by(Task.created_at.asc(), Task.id.asc())
        elif sort == "created_desc":
            query = query.order_by(Task.created_at.desc(), Task.id.desc())
        elif sort == "deadline_asc":
            query = query.order_by(
                deadline_expr.asc().nulls_last(),
                priority_expr.asc(),
                Task.created_at.asc(),
                Room.floor.asc(),
                Room.number.asc(),
                Task.id.asc(),
            )
        elif sort == "room_asc":
            query = query.order_by(
                Room.floor.asc(),
                Room.number.asc(),
                priority_expr.asc(),
                Task.id.asc(),
            )
        else:
            if status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED):
                query = query.order_by(Task.completed_at.desc().nulls_last(), Task.id.desc())
            else:
                query = query.order_by(
                    priority_expr.asc(),
                    deadline_expr.asc().nulls_last(),
                    Task.created_at.asc(),
                    Room.floor.asc(),
                    Room.number.asc(),
                    Task.id.asc(),
                )

        rows = db.execute(query.limit(limit).offset(offset)).all()
        if not rows:
            return TaskPageOut(items=[], total=total, limit=limit, offset=offset, summary=summary)

        page_room_ids = list({room.id for _task, room in rows})
        active_notes = db.scalars(
            select(GuestNote)
            .join(Room, GuestNote.room_id == Room.id)
            .where(
                GuestNote.room_id.in_(page_room_ids),
                Room.status == RoomStatus.OCCUPIED,
                Room.current_stay_id == GuestNote.stay_id,
                or_(GuestNote.valid_until.is_(None), GuestNote.valid_until > now_utc),
            )
            .order_by(GuestNote.created_at.asc(), GuestNote.id.asc())
        ).all()
        notes_by_room: dict[int, list[GuestNoteOut]] = {rid: [] for rid in page_room_ids}
        skip_rooms: set[int] = set()
        for note in active_notes:
            notes_by_room[note.room_id].append(GuestNoteOut.model_validate(note))
            if note.type == GuestNoteType.SKIP_CLEANING:
                skip_rooms.add(note.room_id)

        items: list[TaskBoardItemOut] = []
        for task, room in rows:
            rank, tier, reason, arrival_deadline = _describe_task_priority(
                task, room, now_utc, today_start, today_end
            )
            items.append(
                TaskBoardItemOut(
                    id=task.id,
                    room_id=room.id,
                    room_number=room.number,
                    room_floor=room.floor,
                    room_type=room.room_type,
                    room_status=RoomStatus(room.status),
                    stay_id=task.stay_id,
                    assigned_cleaner_id=task.assigned_cleaner_id,
                    assigned_cleaner_name=task.assigned_cleaner.name
                    if task.assigned_cleaner
                    else None,
                    source_request_id=task.source_request_id,
                    type=TaskType(task.type),
                    description=task.description,
                    quantity=task.quantity,
                    estimated_minutes=task.estimated_minutes,
                    due_at=task.due_at,
                    status=TaskStatus(task.status),
                    created_at=task.created_at,
                    completed_at=task.completed_at,
                    arrival_deadline=arrival_deadline,
                    priority_tier=tier,
                    priority_rank=rank,
                    priority_reason=reason,
                    guest_notes=notes_by_room.get(room.id, []),
                    has_skip_cleaning=room.id in skip_rooms,
                )
            )

        return TaskPageOut(items=items, total=total, limit=limit, offset=offset, summary=summary)


def assign_task_cleaner(db: Session, task_id: int, cleaner_id: int | None) -> TaskOut:
    """Assign, reassign, or unassign a cleaner on an active task without altering room state."""
    with db.begin():
        task_room_id = db.scalar(select(Task.room_id).where(Task.id == task_id))
        if task_room_id is None:
            raise NotFoundError("TASK_NOT_FOUND", f"Task {task_id} not found")

        # Global lock order: rooms -> tasks
        db.scalar(select(Room).where(Room.id == task_room_id).with_for_update())
        task = db.scalar(
            select(Task)
            .options(selectinload(Task.assigned_cleaner))
            .where(Task.id == task_id)
            .with_for_update()
        )
        if task is None:
            raise NotFoundError("TASK_NOT_FOUND", f"Task {task_id} not found")

        if task.status != TaskStatus.PENDING:
            raise ConflictError(
                "TASK_NOT_PENDING",
                f"Cannot change assignment on a {task.status} task.",
            )

        cleaner = db.get(Cleaner, cleaner_id) if cleaner_id is not None else None
        if cleaner_id is not None and cleaner is None:
            raise NotFoundError("CLEANER_NOT_FOUND", f"Cleaner {cleaner_id} not found")
        task.assigned_cleaner = cleaner

        db.flush()
        return task_to_schema(task)


def bulk_assign_tasks(
    db: Session, task_ids: list[int], cleaner_id: int | None
) -> BulkTaskAssignOut:
    """Atomically assign or unassign a cleaner across pending tasks in lock order."""
    with db.begin():
        cleaner = db.get(Cleaner, cleaner_id) if cleaner_id is not None else None
        if cleaner_id is not None and cleaner is None:
            raise NotFoundError("CLEANER_NOT_FOUND", f"Cleaner {cleaner_id} not found")

        task_room_pairs = db.execute(
            select(Task.id, Task.room_id).where(Task.id.in_(task_ids))
        ).all()
        found_ids = {tid for tid, _rid in task_room_pairs}
        missing_ids = [tid for tid in task_ids if tid not in found_ids]
        if missing_ids:
            raise NotFoundError(
                "TASK_NOT_FOUND",
                f"Task(s) not found: {', '.join(str(tid) for tid in missing_ids[:5])}",
            )

        room_ids = sorted({rid for _tid, rid in task_room_pairs})
        # Global deterministic lock order: rooms by id -> tasks by id
        db.scalars(
            select(Room).where(Room.id.in_(room_ids)).order_by(Room.id).with_for_update()
        ).all()
        locked_tasks = list(
            db.scalars(
                select(Task)
                .options(selectinload(Task.assigned_cleaner))
                .where(Task.id.in_(task_ids))
                .order_by(Task.id)
                .with_for_update()
            ).all()
        )
        if len(locked_tasks) != len(task_ids):
            raise NotFoundError("TASK_NOT_FOUND", "One or more selected tasks no longer exist.")

        non_pending = [t for t in locked_tasks if t.status != TaskStatus.PENDING]
        if non_pending:
            first = non_pending[0]
            raise ConflictError(
                "TASK_NOT_PENDING",
                f"Task #{first.id} is {first.status} and cannot be reassigned.",
            )

        for task in locked_tasks:
            task.assigned_cleaner = cleaner
        db.flush()

        by_id = {task.id: task for task in locked_tasks}
        ordered_tasks = [task_to_schema(by_id[tid]) for tid in task_ids]
        return BulkTaskAssignOut(
            updated_count=len(ordered_tasks),
            cleaner=CleanerOut.model_validate(cleaner) if cleaner is not None else None,
            tasks=ordered_tasks,
        )


def complete_task(db: Session, task_id: int) -> TaskCompleteOut:
    """Complete a task; turnover_cleaning flips a dirty room ready while service tasks do not."""
    with db.begin():
        task_room_id = db.scalar(select(Task.room_id).where(Task.id == task_id))
        if task_room_id is None:
            raise NotFoundError("TASK_NOT_FOUND", f"Task {task_id} not found")

        # Global lock order: rooms -> tasks
        room = db.scalar(select(Room).where(Room.id == task_room_id).with_for_update())
        task = db.scalar(
            select(Task)
            .options(selectinload(Task.assigned_cleaner))
            .where(Task.id == task_id)
            .with_for_update()
        )
        if room is None or task is None:
            raise NotFoundError("TASK_NOT_FOUND", f"Task {task_id} not found")

        if task.status != TaskStatus.PENDING:
            raise ConflictError(
                "TASK_NOT_PENDING",
                f"Task {task.id} is {task.status} and cannot be completed.",
            )

        now_utc = datetime.now(UTC)
        if task.type == TaskType.TURNOVER_CLEANING:
            if room.status != RoomStatus.DIRTY:
                raise ConflictError(
                    "ROOM_NOT_DIRTY",
                    (
                        f"Room {room.number} is {room.status}; "
                        "stale turnover task cannot mark it ready."
                    ),
                )
            room.status = RoomStatus.READY
            room.updated_at = now_utc

        task.status = TaskStatus.COMPLETED
        task.completed_at = now_utc
        db.flush()

        return TaskCompleteOut(
            task=task_to_schema(task),
            room_status=RoomStatus(room.status),
            room_number=room.number,
        )


def get_cleaners_workload(db: Session, *, now_utc: datetime | None = None) -> CleanerWorkloadOut:
    now_utc = now_utc or datetime.now(UTC)
    hotel_tz = get_settings().hotel_tz
    today_start, today_end = hotel_day_bounds_utc(now_utc, hotel_tz)
    priority_expr = _task_priority_case(now_utc, today_start, today_end)

    with db.begin():
        cleaners = list(db.scalars(select(Cleaner).order_by(Cleaner.name.asc())).all())
        rows = db.execute(
            select(
                Task.assigned_cleaner_id.label("cleaner_id"),
                Room.floor.label("floor"),
                func.count(Task.id).filter(Task.status == TaskStatus.PENDING).label("pending"),
                func.count(Task.id)
                .filter(
                    Task.status == TaskStatus.PENDING,
                    Task.type == TaskType.TURNOVER_CLEANING,
                )
                .label("turnover_pending"),
                func.count(Task.id)
                .filter(
                    Task.status == TaskStatus.PENDING,
                    Task.type != TaskType.TURNOVER_CLEANING,
                )
                .label("service_pending"),
                func.count(Task.id).filter(priority_expr.in_((1, 2))).label("urgent_pending"),
                func.count(Task.id)
                .filter(
                    Task.status == TaskStatus.COMPLETED,
                    Task.completed_at.is_not(None),
                    Task.completed_at >= today_start,
                    Task.completed_at < today_end,
                )
                .label("completed_today"),
            )
            .select_from(Task)
            .join(Room, Task.room_id == Room.id)
            .group_by(Task.assigned_cleaner_id, Room.floor)
        ).all()

        stats: dict[int, dict] = {
            c.id: {
                "pending": 0,
                "turnover": 0,
                "service": 0,
                "urgent": 0,
                "completed_today": 0,
                "floors": set(),
            }
            for c in cleaners
        }
        unassigned = {
            "total_pending": 0,
            "turnover_pending": 0,
            "service_pending": 0,
            "urgent_pending": 0,
        }

        for row in rows:
            if row.cleaner_id is None:
                unassigned["total_pending"] += row.pending or 0
                unassigned["turnover_pending"] += row.turnover_pending or 0
                unassigned["service_pending"] += row.service_pending or 0
                unassigned["urgent_pending"] += row.urgent_pending or 0
                continue
            bucket = stats.get(row.cleaner_id)
            if bucket is None:
                continue
            pending = row.pending or 0
            bucket["pending"] += pending
            bucket["turnover"] += row.turnover_pending or 0
            bucket["service"] += row.service_pending or 0
            bucket["urgent"] += row.urgent_pending or 0
            bucket["completed_today"] += row.completed_today or 0
            if pending > 0:
                bucket["floors"].add(row.floor)

        items = [
            CleanerWorkloadItemOut(
                id=c.id,
                name=c.name,
                pending_count=stats[c.id]["pending"],
                turnover_pending_count=stats[c.id]["turnover"],
                service_pending_count=stats[c.id]["service"],
                urgent_pending_count=stats[c.id]["urgent"],
                completed_today_count=stats[c.id]["completed_today"],
                floors=sorted(stats[c.id]["floors"]),
            )
            for c in cleaners
        ]
        total_assigned = sum(item.pending_count for item in items)
        avg = round(total_assigned / len(items), 1) if items else 0.0
        return CleanerWorkloadOut(
            cleaners=items,
            unassigned=UnassignedWorkloadOut(**unassigned),
            average_pending_per_cleaner=avg,
        )
