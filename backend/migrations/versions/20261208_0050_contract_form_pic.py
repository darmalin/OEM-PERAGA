"""contract contact person: Mr./Ms., job title, phone

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-08

Owner request 2026-12-07: the exhibitor fills in the Application and Contract Form in the
portal. Its contact person carries Mr./Ms., a job title, and a phone; contracts already made
take them from their lead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("exhibitor_contracts", sa.Column("pic_salutation", sa.String(10)))
    op.add_column("exhibitor_contracts", sa.Column("pic_job_title", sa.String(200)))
    op.add_column("exhibitor_contracts", sa.Column("pic_phone", sa.String(50)))
    op.execute(
        "UPDATE exhibitor_contracts c SET pic_salutation = l.salutation,"
        " pic_job_title = l.job_title, pic_phone = l.phone"
        " FROM exhibitor_leads l WHERE l.id = c.exhibitor_lead_id"
    )


def downgrade() -> None:
    op.drop_column("exhibitor_contracts", "pic_phone")
    op.drop_column("exhibitor_contracts", "pic_job_title")
    op.drop_column("exhibitor_contracts", "pic_salutation")
