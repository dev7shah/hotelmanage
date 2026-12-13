from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models import GuestNoteType, RoomStatus, TaskStatus, TaskType


class ErrorResponse(BaseModel):
    detail: str
    code: str


class HealthOut(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]


class CleanerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class TaskOut(BaseModel):
    id: int
    room_id: int
    stay_id: str | None
    assigned_cleaner_id: int | None
    assigned_cleaner_name: str | None
    source_request_id: int | None
    type: TaskType
    description: str
    quantity: int | None
    status: TaskStatus
    created_at: datetime
    completed_at: datetime | None


class GuestNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room_id: int
    stay_id: str
    source_request_id: int | None
    type: GuestNoteType
    content: str
    valid_until: datetime | None
    created_at: datetime


class RoomSummaryOut(BaseModel):
    id: int
    number: str
    room_type: str
    status: RoomStatus
    current_stay_id: str | None
    next_arrival_at: datetime | None
    updated_at: datetime
    active_turnover_task: TaskOut | None
    assigned_cleaner: CleanerOut | None
    pending_tasks: list[TaskOut]
    pending_task_count: int
    active_notes: list[GuestNoteOut]
    unresolved_request_count: int


class RoomDetailOut(RoomSummaryOut):
    tasks: list[TaskOut]


class TaskAssignIn(BaseModel):
    cleaner_id: int | None = None


class TaskCompleteOut(BaseModel):
    task: TaskOut
    room_status: RoomStatus
    room_number: str
