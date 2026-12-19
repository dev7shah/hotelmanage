from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CleanerOut, CleanerWorkloadOut
from app.services import rooms as room_service
from app.services import tasks as task_service

router = APIRouter(prefix="/api/v1/cleaners", tags=["cleaners"])


@router.get("", response_model=list[CleanerOut])
def get_cleaners(db: Annotated[Session, Depends(get_db)]) -> list[CleanerOut]:
    return room_service.list_cleaners(db)


@router.get("/workload", response_model=CleanerWorkloadOut)
def get_cleaners_workload(
    db: Annotated[Session, Depends(get_db)],
    at: Annotated[AwareDatetime | None, Query()] = None,
) -> CleanerWorkloadOut:
    snapshot_time = at.astimezone(UTC) if at is not None else datetime.now(UTC)
    return task_service.get_cleaners_workload(db, now_utc=snapshot_time)
