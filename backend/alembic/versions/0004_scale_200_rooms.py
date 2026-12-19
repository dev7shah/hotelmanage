"""Scale schema for 20 floors, task durations/deadlines, and operational indexes.

Revision ID: 0004_scale_200_rooms
Revises: 0003_remove_channel_extras
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_scale_200_rooms"
down_revision: str | Sequence[str] | None = "0003_remove_channel_extras"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("rooms", sa.Column("floor", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE rooms
        SET floor = CASE
            WHEN length(number) >= 3
                 AND substring(number FROM 1 FOR length(number) - 2) ~ '^[0-9]+$'
                 AND substring(number FROM 1 FOR length(number) - 2)::integer >= 1
                THEN substring(number FROM 1 FOR length(number) - 2)::integer
            ELSE 1
        END
        """
    )
    op.alter_column("rooms", "floor", nullable=False)
    op.create_check_constraint("ck_rooms_floor", "rooms", "floor >= 1")
    op.create_index("ix_rooms_floor", "rooms", ["floor"])
    op.create_index("ix_rooms_status_floor", "rooms", ["status", "floor"])

    op.add_column("tasks", sa.Column("estimated_minutes", sa.Integer(), nullable=True))
    op.add_column("tasks", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_tasks_estimated_minutes",
        "tasks",
        "estimated_minutes IS NULL OR (estimated_minutes >= 1 AND estimated_minutes <= 480)",
    )
    op.create_index("ix_tasks_status_type", "tasks", ["status", "type"])
    op.create_index("ix_tasks_assigned_status", "tasks", ["assigned_cleaner_id", "status"])
    op.create_index("ix_tasks_completed_at", "tasks", ["completed_at"])


def downgrade() -> None:
    op.drop_index("ix_tasks_completed_at", table_name="tasks")
    op.drop_index("ix_tasks_assigned_status", table_name="tasks")
    op.drop_index("ix_tasks_status_type", table_name="tasks")
    op.drop_constraint("ck_tasks_estimated_minutes", "tasks", type_="check")
    op.drop_column("tasks", "due_at")
    op.drop_column("tasks", "estimated_minutes")

    op.drop_index("ix_rooms_status_floor", table_name="rooms")
    op.drop_index("ix_rooms_floor", table_name="rooms")
    op.drop_constraint("ck_rooms_floor", "rooms", type_="check")
    op.drop_column("rooms", "floor")
