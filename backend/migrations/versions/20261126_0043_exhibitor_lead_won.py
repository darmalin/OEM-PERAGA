"""exhibitor lead stage WON

Revision ID: 0043
Revises: 0042
Create Date: 2026-11-26

Owner request 2026-11-26: a final stage WON, set by hand on an exhibitor once it took part. A
WON lead keeps its booth, portal account, contract, and orders, so the exhibitor rules on the
booth and the account apply to it as well.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "exhibitor_leads"


def _quoted(values: list[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _checks(stages: list[str], booth: list[str], exhibitor: list[str]) -> None:
    rules = {
        "stage_valid": f"stage IN ({_quoted(stages)})",
        "booth_only_when_selling": f"booth_id IS NULL OR stage IN ({_quoted(booth)})",
        "exhibitor_has_booth": f"NOT (stage IN ({_quoted(exhibitor)})) OR booth_id IS NOT NULL",
        "exhibitor_has_account": (
            f"NOT (stage IN ({_quoted(exhibitor)})) OR exhibitor_account_id IS NOT NULL"
        ),
    }
    for name, condition in rules.items():
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def upgrade() -> None:
    _checks(
        ["EXHIBITOR", "LEAD", "LOST", "OPPORTUNITY", "WON"],
        ["EXHIBITOR", "OPPORTUNITY", "WON"],
        ["EXHIBITOR", "WON"],
    )


def downgrade() -> None:
    op.execute("UPDATE exhibitor_leads SET stage = 'EXHIBITOR' WHERE stage = 'WON'")
    _checks(
        ["EXHIBITOR", "LEAD", "LOST", "OPPORTUNITY"], ["EXHIBITOR", "OPPORTUNITY"], ["EXHIBITOR"]
    )
