"""Remove optional guest-channel metadata. Preserve requests, tasks and notes."""

import sqlalchemy as sa

from alembic import op

revision = "0003_remove_channel_extras"
down_revision = "0002_guest_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("whatsapp_replies")
    op.drop_column("guest_requests", "action_code")


def downgrade() -> None:
    op.add_column("guest_requests", sa.Column("action_code", sa.String(32), nullable=True))
    op.create_table("whatsapp_replies", sa.Column("message_id", sa.String(128), primary_key=True))
