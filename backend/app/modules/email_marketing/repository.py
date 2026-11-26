import uuid

from sqlalchemy import Select, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.email_marketing.models import MarketingWorkspace, MarketingWorkspaceMember


def visible_workspaces(member_id: uuid.UUID | None) -> Select[MarketingWorkspace]:
    stmt = select(MarketingWorkspace)
    if member_id is not None:
        membership = select(MarketingWorkspaceMember.workspace_id).where(
            MarketingWorkspaceMember.workspace_id == MarketingWorkspace.id,
            MarketingWorkspaceMember.user_id == member_id,
        )
        stmt = stmt.where(membership.exists())
    return stmt


async def list_workspaces(
    session: AsyncSession, member_id: uuid.UUID | None
) -> list[MarketingWorkspace]:
    stmt = visible_workspaces(member_id).order_by(MarketingWorkspace.name, MarketingWorkspace.id)
    return list(await session.scalars(stmt))


async def get_workspace(
    session: AsyncSession,
    member_id: uuid.UUID | None,
    workspace_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> MarketingWorkspace | None:
    stmt = visible_workspaces(member_id).where(MarketingWorkspace.id == workspace_id)
    if for_update:
        stmt = stmt.with_for_update()
    return (await session.scalars(stmt)).one_or_none()


async def member_ids(session: AsyncSession, workspace_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        await session.scalars(
            select(MarketingWorkspaceMember.user_id).where(
                MarketingWorkspaceMember.workspace_id == workspace_id
            )
        )
    )


async def replace_members(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    before: set[uuid.UUID],
    after: set[uuid.UUID],
) -> None:
    if removed := before - after:
        await session.execute(
            delete(MarketingWorkspaceMember).where(
                MarketingWorkspaceMember.workspace_id == workspace_id,
                MarketingWorkspaceMember.user_id.in_(removed),
            )
        )
    session.add_all(
        MarketingWorkspaceMember(workspace_id=workspace_id, user_id=user_id)
        for user_id in after - before
    )
