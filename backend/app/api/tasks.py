from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import TaskType
from app.schemas import (
    BulkTaskAssignIn,
    BulkTaskAssignOut,
    PriorityLevel,
    TaskAssignIn,
    TaskCompleteOut,
    TaskOut,
    TaskPageOut,
)
from app.services import tasks as task_service

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.get("", response_model=TaskPageOut)
def get_tasks(
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[Literal["pending", "completed", "cancelled", "all"], Query()] = "pending",
    task_type: Annotated[TaskType | None, Query(alias="type")] = None,
    floor: Annotated[int | None, Query(ge=1, le=50)] = None,
    cleaner_id: Annotated[int | None, Query(ge=1)] = None,
    unassigned: Annotated[bool, Query()] = False,
    priority: Annotated[PriorityLevel | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    sort: Annotated[
        Literal["priority", "created_asc", "created_desc", "deadline_asc", "room_asc"], Query()
    ] = "priority",
    at: Annotated[AwareDatetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> TaskPageOut:
    snapshot_time = at.astimezone(UTC) if at is not None else datetime.now(UTC)
    return task_service.list_tasks(
        db,
        status=status,
        task_type=task_type,
        floor=floor,
        cleaner_id=cleaner_id,
        unassigned=unassigned,
        priority=priority,
        search=search,
        sort=sort,
        now_utc=snapshot_time,
        limit=limit,
        offset=offset,
    )


@router.patch("/bulk-assignment", response_model=BulkTaskAssignOut)
def bulk_assign_cleaners(
    payload: BulkTaskAssignIn,
    db: Annotated[Session, Depends(get_db)],
) -> BulkTaskAssignOut:
    return task_service.bulk_assign_tasks(
        db,
        task_ids=payload.task_ids,
        cleaner_id=payload.cleaner_id,
    )


@router.patch("/{task_id}/assignment", response_model=TaskOut)
def assign_cleaner(
    task_id: int,
    payload: TaskAssignIn,
    db: Annotated[Session, Depends(get_db)],
) -> TaskOut:
    return task_service.assign_task_cleaner(db, task_id=task_id, cleaner_id=payload.cleaner_id)


@router.post("/{task_id}/complete", response_model=TaskCompleteOut)
def complete_task(task_id: int, db: Annotated[Session, Depends(get_db)]) -> TaskCompleteOut:
    return task_service.complete_task(db, task_id=task_id)
