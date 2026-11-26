"""Email Marketing templates, leads, groups, campaigns and recipient snapshots."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

PREFIX = "email_marketing_"
KINDS = "'QR_CONFIRMATION', 'PASSWORD_RESET', 'FOLLOWUP_REMINDER', 'TEST', 'ORDER_RECEIVED', 'ORDER_ALERT'"


def ref(name: str, target: str, *, primary_key: bool = False, nullable: bool = False) -> sa.Column:
    return sa.Column(
        name, sa.Uuid(), sa.ForeignKey(f"{target}.id"), primary_key=primary_key, nullable=nullable
    )


def table(name: str, *columns: sa.Column | sa.Constraint) -> None:
    op.create_table(
        PREFIX + name,
        sa.Column("id", sa.Uuid(), primary_key=True),
        ref("workspace_id", PREFIX + "workspaces"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        *columns,
    )


def email_kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_email_jobs_kind_valid"), "email_jobs", type_="check")
    op.create_check_constraint(op.f("ck_email_jobs_kind_valid"), "email_jobs", f"kind IN ({kinds})")


def upgrade() -> None:
    op.add_column(
        "email_accounts",
        sa.Column("marketing_only", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(PREFIX + "workspaces", ref("smtp_account_id", "email_accounts", nullable=True))
    table(
        "templates",
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("blocks", JSONB(), nullable=False),
    )
    table(
        "groups",
        sa.Column("name", sa.String(160), nullable=False),
        sa.UniqueConstraint("workspace_id", "name"),
    )
    table(
        "leads",
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("opted_in", sa.Boolean(), nullable=False),
        sa.Column("unsubscribe_token", sa.Uuid(), nullable=False, unique=True),
        sa.Column("unsubscribed", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("workspace_id", "email"),
    )
    op.create_table(
        PREFIX + "group_members",
        ref("group_id", PREFIX + "groups", primary_key=True),
        ref("lead_id", PREFIX + "leads", primary_key=True),
    )
    table(
        "campaigns",
        sa.Column("name", sa.String(160), nullable=False),
        ref("template_id", PREFIX + "templates"),
        ref("group_id", PREFIX + "groups"),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("blocks", JSONB(), nullable=False),
        ref("account_id", "email_accounts", nullable=True),
    )
    op.create_table(
        PREFIX + "recipients",
        ref("campaign_id", PREFIX + "campaigns", primary_key=True),
        ref("lead_id", PREFIX + "leads", primary_key=True),
        ref("job_id", "email_jobs"),
        sa.UniqueConstraint("job_id"),
    )
    for name, column in (
        ("templates", "workspace_id"),
        ("campaigns", "workspace_id"),
        ("group_members", "lead_id"),
    ):
        op.create_index(f"ix_{PREFIX}{name}_{column}", PREFIX + name, [column])
    email_kinds(KINDS + ", 'MARKETING_CAMPAIGN'")


def downgrade() -> None:
    op.drop_table(PREFIX + "recipients")
    op.execute("DELETE FROM outbox_events WHERE event_type = 'mail.marketing_campaign'")
    op.execute("ALTER TABLE email_logs DISABLE TRIGGER email_logs_append_only")
    op.execute(
        "DELETE FROM email_logs WHERE email_job_id IN (SELECT id FROM email_jobs WHERE kind = 'MARKETING_CAMPAIGN')"
    )
    op.execute("ALTER TABLE email_logs ENABLE TRIGGER email_logs_append_only")
    op.execute("DELETE FROM email_jobs WHERE kind = 'MARKETING_CAMPAIGN'")
    email_kinds(KINDS)
    for name in ("campaigns", "group_members", "leads", "groups", "templates"):
        op.drop_table(PREFIX + name)
    op.drop_constraint(
        op.f("fk_email_marketing_workspaces_smtp_account_id_email_accounts"),
        PREFIX + "workspaces",
        type_="foreignkey",
    )
    op.drop_column(PREFIX + "workspaces", "smtp_account_id")
    op.drop_column("email_accounts", "marketing_only")
