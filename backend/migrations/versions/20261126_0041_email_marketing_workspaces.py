"""Email Marketing workspaces, members, and permissions.

Revision ID: 0041
Revises: 0040
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = {
    "email_marketing.access": "Access Email Marketing",
    "email_marketing.workspace.read": "View assigned email marketing workspaces",
    "email_marketing.workspace.manage": "Create and manage email marketing workspaces",
}


def upgrade() -> None:
    op.create_table(
        "email_marketing_workspaces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("country", sa.String(100)),
        sa.Column("exhibition_id", sa.Uuid(), sa.ForeignKey("exhibitions.id", ondelete="SET NULL")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_email_marketing_workspaces_exhibition_id",
        "email_marketing_workspaces",
        ["exhibition_id"],
    )
    op.create_table(
        "email_marketing_workspace_members",
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("email_marketing_workspaces.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
    )
    op.create_index(
        "ix_email_marketing_workspace_members_user_id",
        "email_marketing_workspace_members",
        ["user_id"],
    )
    for code, description in PERMISSIONS.items():
        op.execute(
            sa.text(
                "INSERT INTO permissions (id, code, description) "
                "VALUES (gen_random_uuid(), :code, :description) ON CONFLICT (code) DO NOTHING"
            ).bindparams(code=code, description=description)
        )
    op.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM roles r, permissions p "
            "WHERE r.code = 'SUPER_ADMIN' AND p.code = ANY(:codes) ON CONFLICT DO NOTHING"
        ).bindparams(codes=list(PERMISSIONS))
    )


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM permissions WHERE code = ANY(:codes)").bindparams(
            codes=list(PERMISSIONS)
        )
    )
    op.drop_table("email_marketing_workspace_members")
    op.drop_table("email_marketing_workspaces")
