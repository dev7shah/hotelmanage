"""Record deterministic catalog actions and WhatsApp reply deduplication IDs."""

import sqlalchemy as sa

from alembic import op

revision = "0002_guest_actions"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("guest_requests", sa.Column("action_code", sa.String(32), nullable=True))
    op.create_table("whatsapp_replies", sa.Column("message_id", sa.String(128), primary_key=True))


def downgrade() -> None:
    op.drop_table("whatsapp_replies")
    op.drop_column("guest_requests", "action_code")
