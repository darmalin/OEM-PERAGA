import uuid
from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.authorization import AuthContext
from app.core.errors import NotFound, PermissionDenied
from app.modules.email_marketing import repository as repo
from app.modules.email_marketing.models import MarketingWorkspace
from app.modules.email_marketing.schemas import WorkspaceCreate, WorkspaceOut, WorkspaceUpdate
from app.modules.exhibitions import service as exhibitions
from app.modules.identity import service as identity
from app.modules.identity.rules import ScopeType

ACCESS = "email_marketing.access"
READ = "email_marketing.workspace.read"
MANAGE = "email_marketing.workspace.manage"
FIELDS = ("name", "country", "exhibition_id")


def workspace_scope(ctx: AuthContext, permission: str) -> uuid.UUID | None:
    if not ctx.has_global(ACCESS) or not ctx.has_global(permission):
        raise PermissionDenied()
    if any(
        g.role_code == "SUPER_ADMIN" and g.edition_id is None and g.scope_type == ScopeType.EDITION
        for g in ctx.grants
    ):
        return None
    return ctx.user.id


def workspace_out(
    workspace: MarketingWorkspace, member_emails: list[str] | None = None
) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        country=workspace.country,
        exhibition_id=workspace.exhibition_id,
        member_emails=member_emails,
    )


async def check_exhibition(
    session: AsyncSession, ctx: AuthContext, exhibition_id: uuid.UUID | None
) -> None:
    if exhibition_id is not None:
        if not ctx.has("exhibition.read"):
            raise PermissionDenied()
        await exhibitions.get_exhibition(
            session, replace(ctx, permission="exhibition.read"), exhibition_id
        )


async def list_workspaces(session: AsyncSession, ctx: AuthContext) -> list[WorkspaceOut]:
    scope = workspace_scope(ctx, READ)
    return [workspace_out(workspace) for workspace in await repo.list_workspaces(session, scope)]


async def get_workspace(
    session: AsyncSession, ctx: AuthContext, workspace_id: uuid.UUID
) -> WorkspaceOut:
    workspace = await repo.get_workspace(session, workspace_scope(ctx, READ), workspace_id)
    if workspace is None:
        raise NotFound("Workspace not found.")
    emails = None
    if ctx.has_global(MANAGE):
        emails = await identity.user_emails(session, await repo.member_ids(session, workspace_id))
    return workspace_out(workspace, emails)


async def create_workspace(
    session: AsyncSession, ctx: AuthContext, data: WorkspaceCreate
) -> WorkspaceOut:
    scope = workspace_scope(ctx, MANAGE)
    await check_exhibition(session, ctx, data.exhibition_id)
    members = await identity.active_user_ids_by_email(session, data.member_emails)
    if scope is not None:
        members.add(scope)
    workspace = MarketingWorkspace(
        name=data.name, country=data.country, exhibition_id=data.exhibition_id
    )
    session.add(workspace)
    await session.flush()
    await repo.replace_members(session, workspace.id, set(), members)
    await audit.record(
        session,
        entity_type="email_marketing_workspace",
        entity_id=workspace.id,
        action="created",
        after={**audit.snapshot(workspace, FIELDS), "member_ids": sorted(members)},
    )
    return workspace_out(workspace, await identity.user_emails(session, members))


async def update_workspace(
    session: AsyncSession, ctx: AuthContext, workspace_id: uuid.UUID, data: WorkspaceUpdate
) -> WorkspaceOut:
    scope = workspace_scope(ctx, MANAGE)
    workspace = await repo.get_workspace(session, scope, workspace_id, for_update=True)
    if workspace is None:
        raise NotFound("Workspace not found.")
    members = await repo.member_ids(session, workspace_id)
    # Recheck after obtaining the row lock in case another manager revoked access.
    if scope is not None and scope not in members:
        raise NotFound("Workspace not found.")
    before = {**audit.snapshot(workspace, FIELDS), "member_ids": sorted(members)}
    if "exhibition_id" in data.model_fields_set and data.exhibition_id != workspace.exhibition_id:
        await check_exhibition(session, ctx, data.exhibition_id)
        workspace.exhibition_id = data.exhibition_id
    if "country" in data.model_fields_set:
        workspace.country = data.country
    if data.name is not None:
        workspace.name = data.name
    if data.member_emails is not None:
        updated = await identity.active_user_ids_by_email(session, data.member_emails)
        await repo.replace_members(session, workspace_id, members, updated)
        members = updated
    await audit.record(
        session,
        entity_type="email_marketing_workspace",
        entity_id=workspace_id,
        action="updated",
        before=before,
        after={**audit.snapshot(workspace, FIELDS), "member_ids": sorted(members)},
    )
    return workspace_out(workspace, await identity.user_emails(session, members))
