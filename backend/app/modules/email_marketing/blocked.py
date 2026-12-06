import uuid

from sqlalchemy import Exists, delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.modules.email_marketing.models import MarketingBlockedAddress, MarketingLead
from app.modules.email_marketing.schemas import BlockedEmail


def manual_block_exists() -> Exists:
    return (
        select(MarketingBlockedAddress.email)
        .where(
            MarketingBlockedAddress.workspace_id == MarketingLead.workspace_id,
            MarketingBlockedAddress.email == MarketingLead.email,
        )
        .exists()
    )


async def list_blocked(session: AsyncSession, workspace_id: uuid.UUID) -> list[BlockedEmail]:
    automatic = await session.execute(
        select(MarketingLead.email, MarketingLead.name, MarketingLead.bounced_at).where(
            MarketingLead.workspace_id == workspace_id, MarketingLead.bounced_at.is_not(None)
        )
    )
    items = {
        email: BlockedEmail(email=email, name=name, blocked_at=when, source="Delivery failure")
        for email, name, when in automatic
        if when is not None
    }
    manual = await session.execute(
        select(
            MarketingBlockedAddress.email, MarketingLead.name, MarketingBlockedAddress.blocked_at
        )
        .outerjoin(
            MarketingLead,
            (MarketingLead.workspace_id == MarketingBlockedAddress.workspace_id)
            & (MarketingLead.email == MarketingBlockedAddress.email),
        )
        .where(MarketingBlockedAddress.workspace_id == workspace_id)
    )
    for email, name, when in manual:
        items[email] = BlockedEmail(email=email, name=name or "", blocked_at=when, source="Manual")
    return sorted(items.values(), key=lambda item: (item.blocked_at, item.email), reverse=True)


async def add(session: AsyncSession, workspace_id: uuid.UUID, emails: list[str]) -> int:
    if not emails:
        return 0
    stmt = (
        insert(MarketingBlockedAddress)
        .on_conflict_do_nothing()
        .returning(MarketingBlockedAddress.email)
    )
    added = list(
        await session.scalars(
            stmt, [{"workspace_id": workspace_id, "email": email.lower()} for email in emails]
        )
    )
    if added:
        await audit.record(
            session,
            entity_type="email_marketing_workspace",
            entity_id=workspace_id,
            action="addresses_blocked",
            after={"count": len(added)},
        )
    return len(added)


async def remove(session: AsyncSession, workspace_id: uuid.UUID, email: str) -> None:
    email = email.lower()
    manual = await session.scalar(
        delete(MarketingBlockedAddress)
        .where(
            MarketingBlockedAddress.workspace_id == workspace_id,
            MarketingBlockedAddress.email == email,
        )
        .returning(MarketingBlockedAddress.email)
    )
    automatic = await session.scalar(
        update(MarketingLead)
        .where(
            MarketingLead.workspace_id == workspace_id,
            MarketingLead.email == email,
            MarketingLead.bounced_at.is_not(None),
        )
        .values(bounced_at=None)
        .returning(MarketingLead.id)
    )
    if manual or automatic:
        await audit.record(
            session,
            entity_type="email_marketing_workspace",
            entity_id=workspace_id,
            action="address_unblocked",
            after={"email": email},
        )
