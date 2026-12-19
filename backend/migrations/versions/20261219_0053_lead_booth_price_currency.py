"""lead booth price currency: an accepted quotation's currency may differ from the booth's

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-19

Accepting an IDR quotation on a USD booth set the lead's agreed price in IDR, while the lead
and its contract still read the booth's USD. The lead now keeps its price's currency: an
accepted quotation's where there is one, else the booth's.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("exhibitor_leads", sa.Column("booth_price_currency", sa.String(3)))
    op.execute(
        """
        UPDATE exhibitor_leads l
        SET booth_price_currency = COALESCE(
            (SELECT q.currency FROM exhibitor_quotations q
             WHERE q.exhibitor_lead_id = l.id AND q.status = 'ACCEPTED' LIMIT 1),
            (SELECT b.currency FROM booths b WHERE b.id = l.booth_id)
        )
        WHERE l.booth_price IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_column("exhibitor_leads", "booth_price_currency")
