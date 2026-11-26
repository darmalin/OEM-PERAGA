"""email marketing opens, clicks and bounces

Revision ID: 0044
Revises: 0043
Create Date: 2026-11-26

Owner request 2026-11-26: campaign reports show who opened, who clicked, and which addresses
bounced. Opens and clicks come through per-recipient tracking links (track_token); bounces are
read from the SMTP account's mailbox (cPanel has no delivery webhooks, so no spam reports). A
hard bounce marks the lead, and later campaigns skip it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECIPIENTS = "email_marketing_recipients"


def upgrade() -> None:
    op.add_column(
        RECIPIENTS,
        sa.Column(
            "track_token", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
    )
    op.create_unique_constraint(op.f(f"uq_{RECIPIENTS}_track_token"), RECIPIENTS, ["track_token"])
    op.add_column(RECIPIENTS, sa.Column("opened_at", sa.DateTime(timezone=True)))
    op.add_column(
        RECIPIENTS, sa.Column("open_count", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(RECIPIENTS, sa.Column("clicked_at", sa.DateTime(timezone=True)))
    op.add_column(
        RECIPIENTS, sa.Column("click_count", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(RECIPIENTS, sa.Column("bounced_at", sa.DateTime(timezone=True)))
    op.add_column(RECIPIENTS, sa.Column("bounce_type", sa.String(4)))
    op.add_column(RECIPIENTS, sa.Column("bounce_detail", sa.String(300)))
    op.create_check_constraint(
        op.f(f"ck_{RECIPIENTS}_bounce_type"),
        RECIPIENTS,
        "bounce_type IS NULL OR bounce_type IN ('HARD', 'SOFT')",
    )
    op.add_column("email_marketing_leads", sa.Column("bounced_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("email_marketing_leads", "bounced_at")
    op.drop_constraint(op.f(f"ck_{RECIPIENTS}_bounce_type"), RECIPIENTS, type_="check")
    for column in (
        "bounce_detail",
        "bounce_type",
        "bounced_at",
        "click_count",
        "clicked_at",
        "open_count",
        "opened_at",
    ):
        op.drop_column(RECIPIENTS, column)
    op.drop_constraint(op.f(f"uq_{RECIPIENTS}_track_token"), RECIPIENTS, type_="unique")
    op.drop_column(RECIPIENTS, "track_token")
