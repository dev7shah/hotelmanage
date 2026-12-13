"""Initial housekeeping schema with constraints and partial unique indexes.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cleaners",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False, unique=True),
    )

    op.create_table(
        "rooms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("number", sa.String(length=16), nullable=False, unique=True),
        sa.Column("room_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("current_stay_id", sa.String(length=64), nullable=True),
        sa.Column("next_arrival_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_booking_event_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_booking_event_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('occupied', 'dirty', 'ready')", name="ck_rooms_status"),
    )

    op.create_table(
        "guest_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "room_id",
            sa.Integer(),
            sa.ForeignKey("rooms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stay_id", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("external_message_id", sa.String(length=128), nullable=True),
        sa.Column("original_message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("extracted_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('received', 'processed', 'needs_review', 'resolved')",
            name="ck_guest_requests_status",
        ),
    )
    op.create_index("ix_guest_requests_room_id", "guest_requests", ["room_id"])
    op.create_index("ix_guest_requests_stay_id", "guest_requests", ["stay_id"])
    op.create_index("ix_guest_requests_status", "guest_requests", ["status"])
    op.create_index(
        "uq_guest_req_channel_ext_id",
        "guest_requests",
        ["channel", "external_message_id"],
        unique=True,
        postgresql_where=sa.text("external_message_id IS NOT NULL"),
    )

    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "room_id",
            sa.Integer(),
            sa.ForeignKey("rooms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stay_id", sa.String(length=64), nullable=True),
        sa.Column(
            "assigned_cleaner_id",
            sa.Integer(),
            sa.ForeignKey("cleaners.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_request_id",
            sa.Integer(),
            sa.ForeignKey("guest_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "type IN ('turnover_cleaning', 'stayover_cleaning', "
            "'amenity_delivery', 'other_housekeeping')",
            name="ck_tasks_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'cancelled')",
            name="ck_tasks_status",
        ),
        sa.CheckConstraint(
            "quantity IS NULL OR (quantity >= 1 AND quantity <= 50)",
            name="ck_tasks_quantity",
        ),
    )
    op.create_index("ix_tasks_room_id", "tasks", ["room_id"])
    op.create_index("ix_tasks_stay_id", "tasks", ["stay_id"])
    op.create_index("ix_tasks_assigned_cleaner_id", "tasks", ["assigned_cleaner_id"])
    op.create_index("ix_tasks_source_request_id", "tasks", ["source_request_id"])
    op.create_index("ix_tasks_status", "tasks", ["status"])
    op.create_index(
        "uq_room_one_pending_turnover",
        "tasks",
        ["room_id"],
        unique=True,
        postgresql_where=sa.text("type = 'turnover_cleaning' AND status = 'pending'"),
    )

    op.create_table(
        "guest_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "room_id",
            sa.Integer(),
            sa.ForeignKey("rooms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("stay_id", sa.String(length=64), nullable=False),
        sa.Column(
            "source_request_id",
            sa.Integer(),
            sa.ForeignKey("guest_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "type IN ('skip_cleaning', 'preference', 'general')",
            name="ck_guest_notes_type",
        ),
    )
    op.create_index("ix_guest_notes_room_id", "guest_notes", ["room_id"])
    op.create_index("ix_guest_notes_stay_id", "guest_notes", ["stay_id"])
    op.create_index("ix_guest_notes_source_request_id", "guest_notes", ["source_request_id"])

    op.create_table(
        "booking_events",
        sa.Column("event_id", sa.String(length=128), primary_key=True),
        sa.Column(
            "room_id",
            sa.Integer(),
            sa.ForeignKey("rooms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processing_result", sa.String(length=32), nullable=False),
        sa.CheckConstraint("type IN ('checkin', 'checkout')", name="ck_booking_events_type"),
        sa.CheckConstraint(
            "processing_result IN ('applied', 'ignored_stale', 'ignored_redundant')",
            name="ck_booking_events_result",
        ),
    )
    op.create_index("ix_booking_events_room_id", "booking_events", ["room_id"])


def downgrade() -> None:
    op.drop_table("booking_events")
    op.drop_table("guest_notes")
    op.drop_table("tasks")
    op.drop_table("guest_requests")
    op.drop_table("rooms")
    op.drop_table("cleaners")
