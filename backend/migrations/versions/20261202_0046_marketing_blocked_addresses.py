"""Add workspace-level manual email blocks."""

import sqlalchemy as sa
from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

TABLE = "email_marketing_blocked_addresses"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("email_marketing_workspaces.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("email", sa.String(320), primary_key=True),
        sa.Column(
            "blocked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table(TABLE)
