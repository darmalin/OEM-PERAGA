"""Add subject variants to email marketing templates and campaign snapshots."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

TABLES = ("email_marketing_templates", "email_marketing_campaigns")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("subjects", JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_column(table, "subjects")
