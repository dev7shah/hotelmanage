from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class RoomStatus(StrEnum):
    OCCUPIED = "occupied"
    DIRTY = "dirty"
    READY = "ready"


class TaskType(StrEnum):
    TURNOVER_CLEANING = "turnover_cleaning"
    STAYOVER_CLEANING = "stayover_cleaning"
    AMENITY_DELIVERY = "amenity_delivery"
    OTHER_HOUSEKEEPING = "other_housekeeping"


class TaskStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class GuestRequestStatus(StrEnum):
    RECEIVED = "received"
    PROCESSED = "processed"
    NEEDS_REVIEW = "needs_review"
    RESOLVED = "resolved"


class GuestNoteType(StrEnum):
    SKIP_CLEANING = "skip_cleaning"
    PREFERENCE = "preference"
    GENERAL = "general"


class BookingEventType(StrEnum):
    CHECKIN = "checkin"
    CHECKOUT = "checkout"


class BookingProcessingResult(StrEnum):
    APPLIED = "applied"
    IGNORED_STALE = "ignored_stale"
    IGNORED_REDUNDANT = "ignored_redundant"


class WhatsAppReply(Base):
    __tablename__ = "whatsapp_replies"

    message_id: Mapped[str] = mapped_column(String(128), primary_key=True)


class Cleaner(Base):
    __tablename__ = "cleaners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    tasks: Mapped[list["Task"]] = relationship(back_populates="assigned_cleaner")


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("status IN ('occupied', 'dirty', 'ready')", name="ck_rooms_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    room_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=RoomStatus.OCCUPIED)
    current_stay_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    next_arrival_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_booking_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_booking_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tasks: Mapped[list["Task"]] = relationship(back_populates="room", cascade="all, delete-orphan")
    guest_requests: Mapped[list["GuestRequest"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )
    guest_notes: Mapped[list["GuestNote"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )
    booking_events: Mapped[list["BookingEvent"]] = relationship(
        back_populates="room", cascade="all, delete-orphan"
    )


class GuestRequest(Base):
    __tablename__ = "guest_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('received', 'processed', 'needs_review', 'resolved')",
            name="ck_guest_requests_status",
        ),
        Index(
            "uq_guest_req_channel_ext_id",
            "channel",
            "external_message_id",
            unique=True,
            postgresql_where=text("external_message_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stay_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="web")
    action_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    external_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    original_message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=GuestRequestStatus.RECEIVED, index=True
    )
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    room: Mapped["Room"] = relationship(back_populates="guest_requests")
    tasks: Mapped[list["Task"]] = relationship(back_populates="source_request")
    notes: Mapped[list["GuestNote"]] = relationship(back_populates="source_request")


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "type IN ('turnover_cleaning', 'stayover_cleaning', "
            "'amenity_delivery', 'other_housekeeping')",
            name="ck_tasks_type",
        ),
        CheckConstraint("status IN ('pending', 'completed', 'cancelled')", name="ck_tasks_status"),
        CheckConstraint(
            "quantity IS NULL OR (quantity >= 1 AND quantity <= 50)",
            name="ck_tasks_quantity",
        ),
        Index(
            "uq_room_one_pending_turnover",
            "room_id",
            unique=True,
            postgresql_where=text("type = 'turnover_cleaning' AND status = 'pending'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stay_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    assigned_cleaner_id: Mapped[int | None] = mapped_column(
        ForeignKey("cleaners.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("guest_requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=TaskStatus.PENDING, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    room: Mapped["Room"] = relationship(back_populates="tasks")
    assigned_cleaner: Mapped["Cleaner | None"] = relationship(back_populates="tasks")
    source_request: Mapped["GuestRequest | None"] = relationship(back_populates="tasks")


class GuestNote(Base):
    __tablename__ = "guest_notes"
    __table_args__ = (
        CheckConstraint(
            "type IN ('skip_cleaning', 'preference', 'general')",
            name="ck_guest_notes_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stay_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("guest_requests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    room: Mapped["Room"] = relationship(back_populates="guest_notes")
    source_request: Mapped["GuestRequest | None"] = relationship(back_populates="notes")


class BookingEvent(Base):
    __tablename__ = "booking_events"
    __table_args__ = (
        CheckConstraint("type IN ('checkin', 'checkout')", name="ck_booking_events_type"),
        CheckConstraint(
            "processing_result IN ('applied', 'ignored_stale', 'ignored_redundant')",
            name="ck_booking_events_result",
        ),
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    processing_result: Mapped[str] = mapped_column(String(32), nullable=False)

    room: Mapped["Room"] = relationship(back_populates="booking_events")
