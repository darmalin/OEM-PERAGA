"""exhibitor lead details

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-05

Owner request 2026-12-05: the exhibitor's own details on the lead, as on the old Add Exhibitor
form: code, address, city, post code, country, fax, OEM notification email, job title,
website, and intended exhibits. The code is unique per edition when given.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "exhibitor_leads"
COLUMNS = (
    ("exhibitor_code", sa.String(50)),
    ("address", sa.Text()),
    ("city", sa.String(120)),
    ("post_code", sa.String(20)),
    ("country", sa.String(2)),
    ("fax", sa.String(50)),
    ("notification_email", sa.String(320)),
    ("job_title", sa.String(200)),
    ("website", sa.String(500)),
    ("intended_exhibits", sa.Text()),
)


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column(TABLE, sa.Column(name, kind, nullable=True))
    op.create_index(
        "uq_exhibitor_leads_edition_code",
        TABLE,
        ["edition_id", "exhibitor_code"],
        unique=True,
        postgresql_where=sa.text("exhibitor_code IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_exhibitor_leads_edition_code", table_name=TABLE)
    for name, _ in reversed(COLUMNS):
        op.drop_column(TABLE, name)
