from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai.extractor import ExtractedTaskType
from app.models import (
    BookingEventType,
    GuestNoteType,
    GuestRequestStatus,
    RoomStatus,
    TaskStatus,
    TaskType,
)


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
    estimated_minutes: int | None = None
    due_at: datetime | None = None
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
    floor: int
    room_type: str
    status: RoomStatus
    current_stay_id: str | None
    next_arrival_at: datetime | None
    is_arriving_today: bool
    arrival_label: str | None
    updated_at: datetime
    active_turnover_task: TaskOut | None
    assigned_cleaner: CleanerOut | None
    pending_tasks: list[TaskOut]
    pending_task_count: int
    active_notes: list[GuestNoteOut]
    unresolved_request_count: int


class RoomGuestRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stay_id: str
    original_message: str
    status: GuestRequestStatus
    review_reason: str | None
    created_at: datetime


class RoomDetailOut(RoomSummaryOut):
    tasks: list[TaskOut]
    tasks_total: int = 0
    guest_requests: list[RoomGuestRequestOut]


PriorityLevel = Literal["urgent", "high", "normal", "low"]


class FloorSummaryOut(BaseModel):
    floor: int
    total: int
    occupied: int
    dirty: int
    ready: int
    overdue: int
    unassigned_dirty: int
    arrivals_today: int
    pending_tasks: int


class HotelOverviewOut(BaseModel):
    total_rooms: int
    occupied_rooms: int
    dirty_rooms: int
    ready_rooms: int
    arrivals_today: int
    overdue_rooms: int
    unassigned_dirty_rooms: int
    pending_tasks: int
    unresolved_requests: int
    floors: list[FloorSummaryOut]


class RoomTileOut(BaseModel):
    id: int
    number: str
    floor: int
    room_type: str
    status: RoomStatus
    current_stay_id: str | None
    next_arrival_at: datetime | None
    is_arriving_today: bool
    arrival_label: str | None
    assigned_cleaner_id: int | None
    assigned_cleaner_name: str | None
    turnover_task_id: int | None
    turnover_created_at: datetime | None
    pending_task_count: int
    service_task_count: int
    has_unassigned_cleaning: bool
    has_pending_guest_request: bool
    unresolved_request_count: int
    has_guest_preferences: bool
    has_skip_cleaning: bool
    is_overdue: bool
    is_due_soon: bool
    priority_tier: PriorityLevel


class RoomBoardOut(BaseModel):
    rooms: list[RoomTileOut]
    total: int
    floors: list[FloorSummaryOut]


class RoomListItemOut(RoomTileOut):
    priority_rank: int
    priority_reason: str


class RoomListPageOut(BaseModel):
    items: list[RoomListItemOut]
    total: int
    limit: int
    offset: int


class TaskSummaryOut(BaseModel):
    total_pending: int
    unassigned: int
    assigned: int
    completed_today: int
    urgent: int


class TaskBoardItemOut(BaseModel):
    id: int
    room_id: int
    room_number: str
    room_floor: int
    room_type: str
    room_status: RoomStatus
    stay_id: str | None
    assigned_cleaner_id: int | None
    assigned_cleaner_name: str | None
    source_request_id: int | None
    type: TaskType
    description: str
    quantity: int | None
    estimated_minutes: int | None = None
    due_at: datetime | None = None
    status: TaskStatus
    created_at: datetime
    completed_at: datetime | None
    arrival_deadline: datetime | None = None
    priority_tier: PriorityLevel
    priority_rank: int
    priority_reason: str
    guest_notes: list[GuestNoteOut]
    has_skip_cleaning: bool


class TaskPageOut(BaseModel):
    items: list[TaskBoardItemOut]
    total: int
    limit: int
    offset: int
    summary: TaskSummaryOut


class BulkTaskAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_ids: list[int] = Field(min_length=1, max_length=100)
    cleaner_id: int | None = None

    @field_validator("task_ids")
    @classmethod
    def validate_unique_positive_ids(cls, value: list[int]) -> list[int]:
        deduped = list(dict.fromkeys(value))
        if any(task_id <= 0 for task_id in deduped):
            raise ValueError("Task IDs must be positive integers.")
        return deduped


class BulkTaskAssignOut(BaseModel):
    updated_count: int
    cleaner: CleanerOut | None
    tasks: list[TaskOut]


class CleanerWorkloadItemOut(BaseModel):
    id: int
    name: str
    pending_count: int
    turnover_pending_count: int
    service_pending_count: int
    urgent_pending_count: int
    completed_today_count: int
    floors: list[int]


class UnassignedWorkloadOut(BaseModel):
    total_pending: int
    turnover_pending: int
    service_pending: int
    urgent_pending: int


class CleanerWorkloadOut(BaseModel):
    cleaners: list[CleanerWorkloadItemOut]
    unassigned: UnassignedWorkloadOut
    average_pending_per_cleaner: float


class TaskAssignIn(BaseModel):
    cleaner_id: int | None = None


class RoomCheckoutIn(BaseModel):
    stay_id: str = Field(min_length=1, max_length=64)


class BookingEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_id: str = Field(min_length=1, max_length=128)
    type: BookingEventType
    room: str = Field(min_length=1, max_length=16)
    occurred_at: AwareDatetime


class BookingEventOut(BaseModel):
    event_id: str
    room: str
    outcome: Literal["applied", "duplicate", "ignored_stale", "ignored_redundant"]
    room_status: RoomStatus


class TaskCompleteOut(BaseModel):
    task: TaskOut
    room_status: RoomStatus
    room_number: str


class GuestDemoRoomOut(BaseModel):
    room_id: int
    number: str
    stay_id: str


class GuestRequestCreateIn(BaseModel):
    room_id: int
    stay_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=1000)
    external_message_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("message")
    @classmethod
    def strip_non_empty_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned

    @field_validator("external_message_id")
    @classmethod
    def strip_external_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("external_message_id cannot be blank.")
        return cleaned


class ResolveTaskIn(BaseModel):
    type: ExtractedTaskType
    description: str = Field(min_length=1, max_length=255)
    quantity: int | None = Field(default=None, ge=1, le=50)

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Task description cannot be blank.")
        return cleaned


class ResolveNoteIn(BaseModel):
    type: GuestNoteType
    content: str = Field(min_length=1, max_length=500)
    duration: Literal["today", "stay"] | None = None

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Note content cannot be blank.")
        return cleaned


class GuestRequestResolveIn(BaseModel):
    action: Literal["approve", "dismiss"]
    tasks: list[ResolveTaskIn] = Field(default_factory=list, max_length=20)
    notes: list[ResolveNoteIn] = Field(default_factory=list, max_length=20)
    resolution_note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_approve_has_items(self) -> "GuestRequestResolveIn":
        if self.action == "approve" and not self.tasks and not self.notes:
            raise ValueError("Approving a request requires at least one task or note.")
        return self


ProcessingState = Literal[
    "processing",
    "interrupted",
    "needs_review",
    "processed",
    "resolved",
]


class GuestRequestReceipt(BaseModel):
    processing_state: ProcessingState


class GuestRequestOut(BaseModel):
    id: int
    room_id: int
    room_number: str
    room_floor: int = 1
    room_type: str
    stay_id: str
    is_current_stay: bool
    processing_state: ProcessingState
    channel: str
    external_message_id: str | None
    original_message: str
    status: GuestRequestStatus
    review_reason: str | None
    extracted_payload: dict | None
    failure_reason: str | None
    resolution_note: str | None
    created_at: datetime
    processed_at: datetime | None
    reviewed_at: datetime | None
    tasks: list[TaskOut]
    notes: list[GuestNoteOut]


class DemoResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: Literal[True]


class DemoResetOut(BaseModel):
    status: Literal["reset"] = "reset"
    rooms_seeded: int
    cleaners_seeded: int
    reset_at: datetime
