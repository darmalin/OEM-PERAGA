"""stand types by open sides, sales signers, default includes, dated terms, lead PICs

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-07

Owner request 2026-12-07:
- Eight stand types (raw space and shell scheme, one/two/three side open, island). Each
  edition's raw and shell rates are copied to the four types of their kind; RAW and SHELL stay
  valid for quotations already made.
- Settings: what raw space includes, a smallest raw and shell stand, and terms from a date on.
- quotation_signers: each sales person's name, title, and signature for their quotations.
- exhibitor_lead_contacts: more PICs per lead; the lead keeps its main one, now with Mr./Ms.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SIDES = ("ONE_SIDE", "TWO_SIDE", "THREE_SIDE", "ISLAND")
STANDS = [f"{kind}_{side}" for kind in ("RAW", "SHELL") for side in SIDES]


def _stand_check(values: list[str]) -> None:
    op.drop_constraint(
        op.f("ck_exhibitor_quotations_stand_type_valid"), "exhibitor_quotations", type_="check"
    )
    quoted = ", ".join(f"'{v}'" for v in sorted(values))
    op.create_check_constraint(
        op.f("ck_exhibitor_quotations_stand_type_valid"),
        "exhibitor_quotations",
        f"stand_type IN ({quoted})",
    )


def upgrade() -> None:
    op.alter_column("exhibitor_quotations", "stand_type", type_=sa.String(20))
    _stand_check(["RAW", "SHELL", *STANDS])

    op.add_column("quotation_settings", sa.Column("raw_includes", sa.Text(), nullable=True))
    for name in ("raw_min_sqm", "shell_min_sqm"):
        op.add_column(
            "quotation_settings",
            sa.Column(name, sa.Numeric(10, 2), nullable=False, server_default="0"),
        )
    op.add_column(
        "quotation_settings",
        sa.Column("term_schedules", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    # Each RAW / SHELL rate becomes the rate of the four stands of that kind.
    sides = ", ".join(f"('{s}')" for s in SIDES)
    op.execute(
        f"""
        UPDATE quotation_settings q SET rates = COALESCE((
            SELECT jsonb_agg(jsonb_set(r, '{{stand_type}}',
                to_jsonb((r->>'stand_type') || '_' || s.side)))
            FROM jsonb_array_elements(q.rates) r
            CROSS JOIN (VALUES {sides}) AS s(side)
            WHERE r->>'stand_type' IN ('RAW', 'SHELL')
        ), '[]'::jsonb)
        """  # noqa: S608 - constants only
    )

    op.create_table(
        "quotation_signers",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("signature_key", sa.String(200), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_quotation_signers_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_quotation_signers")),
    )

    op.add_column("exhibitor_leads", sa.Column("salutation", sa.String(10), nullable=True))
    op.create_table(
        "exhibitor_lead_contacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("edition_id", sa.Uuid(), nullable=False),
        sa.Column("exhibitor_lead_id", sa.Uuid(), nullable=False),
        sa.Column("salutation", sa.String(10), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("job_title", sa.String(200), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["exhibitor_lead_id", "edition_id"],
            ["exhibitor_leads.id", "exhibitor_leads.edition_id"],
            name="fk_exhibitor_lead_contacts_lead",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_exhibitor_lead_contacts_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_exhibitor_lead_contacts_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exhibitor_lead_contacts")),
    )
    op.create_index(
        "ix_exhibitor_lead_contacts_lead", "exhibitor_lead_contacts", ["exhibitor_lead_id"]
    )
    op.create_index("ix_exhibitor_lead_contacts_edition", "exhibitor_lead_contacts", ["edition_id"])


def downgrade() -> None:
    op.drop_table("exhibitor_lead_contacts")
    op.drop_column("exhibitor_leads", "salutation")
    op.drop_table("quotation_signers")
    op.execute(
        """
        UPDATE quotation_settings q SET rates = COALESCE((
            SELECT jsonb_agg(jsonb_set(r, '{stand_type}', to_jsonb(split_part(r->>'stand_type', '_', 1))))
            FROM jsonb_array_elements(q.rates) r
            WHERE r->>'stand_type' IN ('RAW_TWO_SIDE', 'SHELL_TWO_SIDE')
        ), '[]'::jsonb)
        """
    )
    for name in ("term_schedules", "shell_min_sqm", "raw_min_sqm", "raw_includes"):
        op.drop_column("quotation_settings", name)
    op.execute(
        "UPDATE exhibitor_quotations SET stand_type = split_part(stand_type, '_', 1)"
        " WHERE stand_type NOT IN ('RAW', 'SHELL')"
    )
    _stand_check(["RAW", "SHELL"])
    op.alter_column("exhibitor_quotations", "stand_type", type_=sa.String(10))
