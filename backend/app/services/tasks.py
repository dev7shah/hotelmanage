from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.errors import ConflictError, NotFoundError
from app.models import Cleaner, Room, RoomStatus, Task, TaskStatus, TaskType
from app.schemas import TaskCompleteOut, TaskOut
from app.services.rooms import task_to_schema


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

        if cleaner_id is not None:
            cleaner = db.get(Cleaner, cleaner_id)
            if cleaner is None:
                raise NotFoundError("CLEANER_NOT_FOUND", f"Cleaner {cleaner_id} not found")
            task.assigned_cleaner_id = cleaner.id
            task.assigned_cleaner = cleaner
        else:
            task.assigned_cleaner_id = None
            task.assigned_cleaner = None

        db.flush()
        return task_to_schema(task)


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
