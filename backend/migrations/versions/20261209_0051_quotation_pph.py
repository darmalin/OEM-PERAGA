"""quotation PPh: withheld by the exhibitor, off the total

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-09

Owner request 2026-12-09: an IDR quotation takes PPh (10%, on renting the space) off the total,
as the sales team's sheet does: total = cost + VAT - PPh. The settings hold the rate; quotations
and contracts made before keep no PPh.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(14, 2)


def upgrade() -> None:
    op.add_column(
        "quotation_settings",
        sa.Column("pph_rate", sa.Numeric(5, 2), nullable=False, server_default="10"),
    )
    op.create_check_constraint(
        op.f("ck_quotation_settings_pph_rate_valid"),
        "quotation_settings",
        "pph_rate >= 0 AND pph_rate < 100",
    )
    for table in ("exhibitor_quotations", "exhibitor_contracts"):
        op.add_column(
            table, sa.Column("pph_rate", sa.Numeric(5, 2), nullable=False, server_default="0")
        )
        op.add_column(table, sa.Column("pph_amount", MONEY, nullable=False, server_default="0"))


def downgrade() -> None:
    for table in ("exhibitor_contracts", "exhibitor_quotations"):
        op.drop_column(table, "pph_amount")
        op.drop_column(table, "pph_rate")
    op.drop_constraint(
        op.f("ck_quotation_settings_pph_rate_valid"), "quotation_settings", type_="check"
    )
    op.drop_column("quotation_settings", "pph_rate")
