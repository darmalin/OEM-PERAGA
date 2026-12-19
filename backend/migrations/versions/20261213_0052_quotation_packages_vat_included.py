"""quotation packages, VAT-included prices, and the form's rate table

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-13

The official Application and Contract Forms sell some shows by package (INA2027 BAZAR: 2x2 and 4x2
shell scheme; INA2027 BYB: a 2x3 booth, raw or shell) rather than per sqm. Their USD forms print
"Booth price includes VAT". Each quotation keeps the rate table and packages it printed, so the
contract form can show every option as the paper form does.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "quotation_settings",
        sa.Column(
            "packages", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
    )
    op.add_column(
        "quotation_settings",
        sa.Column(
            "vat_included_currencies",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column("quotation_settings", sa.Column("rate_notes", sa.Text))

    op.add_column("exhibitor_quotations", sa.Column("package_code", sa.String(20)))
    op.add_column("exhibitor_quotations", sa.Column("package_label", sa.String(100)))
    op.add_column(
        "exhibitor_quotations",
        sa.Column("package_qty", sa.Integer, nullable=False, server_default="1"),
    )
    op.add_column(
        "exhibitor_quotations",
        sa.Column("vat_included", sa.Boolean, nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "exhibitor_quotations",
        sa.Column(
            "rate_table", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )
    # The contract form printed "Booth price includes VAT" for any untaxed foreign currency
    # quotation; those keep the line.
    op.execute(
        "UPDATE exhibitor_quotations SET vat_included = true "
        "WHERE currency <> 'IDR' AND vat_amount = 0"
    )
    op.create_check_constraint(
        op.f("ck_exhibitor_quotations_package_qty_positive"),
        "exhibitor_quotations",
        "package_qty >= 1",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_exhibitor_quotations_package_qty_positive"),
        "exhibitor_quotations",
        type_="check",
    )
    for column in ("rate_table", "vat_included", "package_qty", "package_label", "package_code"):
        op.drop_column("exhibitor_quotations", column)
    for column in ("rate_notes", "vat_included_currencies", "packages"):
        op.drop_column("quotation_settings", column)
