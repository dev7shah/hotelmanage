from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import TaskAssignIn, TaskCompleteOut, TaskOut
from app.services import tasks as task_service

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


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
