"""quotation discounts, manual VAT, rounded total, title, sales note

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-06

Owner request 2026-12-06: up to two discounts, each a percentage or an amount; VAT typed in;
a rounded total the cost and VAT follow; a quotation name for the Subject line; a sales note
that is never printed. The existing discount becomes the first entry of `discounts`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "exhibitor_quotations"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column("discounts", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        TABLE, sa.Column("vat_manual", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column(TABLE, sa.Column("rounded_total", sa.Numeric(14, 2), nullable=True))
    op.add_column(
        TABLE,
        sa.Column("rounding_amount", sa.Numeric(14, 2), nullable=False, server_default="0"),
    )
    op.add_column(TABLE, sa.Column("title", sa.String(200), nullable=True))
    op.add_column(TABLE, sa.Column("sales_note", sa.Text(), nullable=True))
    op.execute(
        """
        UPDATE exhibitor_quotations SET discounts = jsonb_build_array(jsonb_build_object(
            'label', COALESCE(discount_label, 'Discount'),
            'percent', discount_percent::text,
            'amount', discount_amount::text))
        WHERE discount_percent > 0
        """
    )


def downgrade() -> None:
    for name in ("sales_note", "title", "rounding_amount", "rounded_total", "vat_manual"):
        op.drop_column(TABLE, name)
    op.drop_column(TABLE, "discounts")
