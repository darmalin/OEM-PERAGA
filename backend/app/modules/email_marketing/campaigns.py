import uuid
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from secrets import choice

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.authorization import AuthContext
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.modules.email_marketing import repository as repo
from app.modules.email_marketing.blocked import manual_block_exists
from app.modules.email_marketing.html_content import personalize
from app.modules.email_marketing.models import (
    MarketingCampaign,
    MarketingGroup,
    MarketingGroupMember,
    MarketingLead,
    MarketingRecipient,
    MarketingTemplate,
    MarketingWorkspace,
)
from app.modules.email_marketing.schemas import (
    CampaignIn,
    CampaignOut,
    CampaignReport,
    GroupIn,
    GroupOut,
    LeadCreate,
    LeadsOut,
    LeadUpdate,
    MarketingLeadOut,
    PeriodReport,
    RecipientOut,
    TemplateIn,
    TemplateOut,
)
from app.modules.email_marketing.service import MANAGE, READ, workspace_scope
from app.modules.mail import service as mail
from app.modules.mail.models import EmailJob
from app.modules.mail.rules import EmailJobStatus, EmailKind

TASK = "email_marketing.deliver_campaign"
MAX_RECIPIENTS = 500


async def workspace_for(
    session: AsyncSession, ctx: AuthContext, workspace_id: uuid.UUID, *, write: bool = False
) -> MarketingWorkspace:
    member = workspace_scope(ctx, MANAGE if write else READ)
    workspace = await repo.get_workspace(session, member, workspace_id, for_update=write)
    if workspace is None or (
        write and member is not None and member not in await repo.member_ids(session, workspace_id)
    ):
        raise NotFound("Workspace not found.")
    return workspace


async def scoped_record[T: (MarketingTemplate, MarketingGroup, MarketingLead, MarketingCampaign)](
    session: AsyncSession, model: type[T], workspace_id: uuid.UUID, record_id: uuid.UUID
) -> T:
    row = (
        await session.scalars(
            select(model).where(model.workspace_id == workspace_id, model.id == record_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFound("Record not found in this workspace.")
    return row


async def list_templates(session: AsyncSession, workspace_id: uuid.UUID) -> list[TemplateOut]:
    rows = await session.scalars(
        select(MarketingTemplate)
        .where(MarketingTemplate.workspace_id == workspace_id)
        .order_by(MarketingTemplate.name, MarketingTemplate.id)
    )
    return [TemplateOut.model_validate(row) for row in rows]


async def save_template(
    session: AsyncSession, workspace_id: uuid.UUID, data: TemplateIn, template_id: uuid.UUID | None
) -> TemplateOut:
    values = data.model_dump(mode="json")
    if template_id is None:
        template = MarketingTemplate(workspace_id=workspace_id, **values)
        session.add(template)
    else:
        template = await scoped_record(session, MarketingTemplate, workspace_id, template_id)
        template.name = data.name
        template.subject = data.subject
        template.subjects = data.subjects
        template.blocks = values["blocks"]
    await session.flush()
    await audit.record(
        session,
        entity_type="email_marketing_template",
        entity_id=template.id,
        action="updated" if template_id else "created",
        after={"workspace_id": workspace_id, "name": template.name},
    )
    return TemplateOut.model_validate(template)


async def group_counts(session: AsyncSession, workspace_id: uuid.UUID) -> list[GroupOut]:
    rows = await session.execute(
        select(MarketingGroup.id, MarketingGroup.name, func.count(MarketingGroupMember.lead_id))
        .outerjoin(MarketingGroupMember)
        .where(MarketingGroup.workspace_id == workspace_id)
        .group_by(MarketingGroup.id)
        .order_by(MarketingGroup.name)
    )
    return [GroupOut(id=group_id, name=name, count=count) for group_id, name, count in rows]


async def create_group(session: AsyncSession, workspace_id: uuid.UUID, data: GroupIn) -> GroupOut:
    existing = await session.scalar(
        select(MarketingGroup.id).where(
            MarketingGroup.workspace_id == workspace_id,
            MarketingGroup.name == data.name,
        )
    )
    if existing is not None:
        raise Conflict("A group with that name already exists.")
    group = MarketingGroup(workspace_id=workspace_id, name=data.name)
    session.add(group)
    await session.flush()
    await audit.record(
        session,
        entity_type="email_marketing_group",
        entity_id=group.id,
        action="created",
        after={"workspace_id": workspace_id, "name": group.name},
    )
    return GroupOut(id=group.id, name=group.name, count=0)


def lead_out(lead: MarketingLead, group_ids: list[uuid.UUID]) -> MarketingLeadOut:
    return MarketingLeadOut(
        id=lead.id,
        name=lead.name,
        email=lead.email,
        opted_in=lead.opted_in,
        unsubscribed=lead.unsubscribed,
        group_ids=group_ids,
    )


async def list_leads(session: AsyncSession, workspace_id: uuid.UUID, page: int) -> LeadsOut:
    total = await session.scalar(
        select(func.count())
        .select_from(MarketingLead)
        .where(MarketingLead.workspace_id == workspace_id)
    )
    leads = list(
        await session.scalars(
            select(MarketingLead)
            .where(MarketingLead.workspace_id == workspace_id)
            .order_by(MarketingLead.id.desc())
            .offset((page - 1) * 50)
            .limit(50)
        )
    )
    groups_by_lead: dict[uuid.UUID, list[uuid.UUID]] = {lead.id: [] for lead in leads}
    if leads:
        memberships = await session.execute(
            select(MarketingGroupMember.lead_id, MarketingGroupMember.group_id).where(
                MarketingGroupMember.lead_id.in_(groups_by_lead)
            )
        )
        for lead_id, group_id in memberships:
            groups_by_lead[lead_id].append(group_id)
    return LeadsOut(
        total=total or 0,
        items=[lead_out(lead, groups_by_lead[lead.id]) for lead in leads],
        groups=await group_counts(session, workspace_id),
    )


async def save_lead(
    session: AsyncSession, workspace_id: uuid.UUID, data: LeadUpdate, lead_id: uuid.UUID | None
) -> MarketingLeadOut:
    groups = sorted(set(data.group_ids))
    if groups:
        found = set(
            await session.scalars(
                select(MarketingGroup.id).where(
                    MarketingGroup.workspace_id == workspace_id,
                    MarketingGroup.id.in_(groups),
                )
            )
        )
        if found != set(groups):
            raise ValidationFailed("Choose groups from this workspace.")
    if isinstance(data, LeadCreate):
        email = data.email.lower()
        duplicate = await session.scalar(
            select(MarketingLead.id).where(
                MarketingLead.workspace_id == workspace_id,
                MarketingLead.email == email,
            )
        )
        if duplicate is not None:
            raise Conflict("This email address already exists in the workspace.")
        lead = MarketingLead(
            workspace_id=workspace_id, email=email, name=data.name, opted_in=data.opted_in
        )
        session.add(lead)
    else:
        if lead_id is None:
            raise NotFound("Lead not found.")
        lead = await scoped_record(session, MarketingLead, workspace_id, lead_id)
        lead.name = data.name
        lead.opted_in = data.opted_in and not lead.unsubscribed
        await session.execute(
            delete(MarketingGroupMember).where(MarketingGroupMember.lead_id == lead.id)
        )
    await session.flush()
    session.add_all(MarketingGroupMember(group_id=group_id, lead_id=lead.id) for group_id in groups)
    await audit.record(
        session,
        entity_type="email_marketing_lead",
        entity_id=lead.id,
        action="updated" if lead_id else "created",
        after={"workspace_id": workspace_id, "group_ids": groups, "opted_in": lead.opted_in},
    )
    return lead_out(lead, groups)


def campaign_out(
    campaign: MarketingCampaign, counts: Counter[str], engaged: Counter[str] | None = None
) -> CampaignOut:
    engaged = engaged or Counter()
    sent = counts["SENT"]
    failed = counts["FAILED"]
    cancelled = counts["CANCELLED"]
    pending = counts["QUEUED"] + counts["SENDING"]
    total = sum(counts.values())
    if not total:
        status = "Draft"
    elif pending:
        status = "Sending"
    elif failed or cancelled:
        status = "Completed with failures"
    else:
        status = "Sent"
    return CampaignOut(
        id=campaign.id,
        name=campaign.name,
        template_id=campaign.template_id,
        group_id=campaign.group_id,
        subject=campaign.subject,
        status=status,
        total=total,
        sent=sent,
        failed=failed,
        cancelled=cancelled,
        pending=pending,
        opened=engaged["opened"],
        clicked=engaged["clicked"],
        bounced=engaged["bounced"],
    )


async def _engagement(
    session: AsyncSession, campaign_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Counter[str]]:
    """Opened, clicked and bounced recipients per campaign."""
    out: dict[uuid.UUID, Counter[str]] = {i: Counter() for i in campaign_ids}
    if not campaign_ids:
        return out
    rows = await session.execute(
        select(
            MarketingRecipient.campaign_id,
            func.count(MarketingRecipient.opened_at),
            func.count(MarketingRecipient.clicked_at),
            func.count(MarketingRecipient.bounce_type),
        )
        .where(MarketingRecipient.campaign_id.in_(campaign_ids))
        .group_by(MarketingRecipient.campaign_id)
    )
    for campaign_id, opened, clicked, bounced in rows:
        out[campaign_id].update(opened=opened, clicked=clicked, bounced=bounced)
    return out


async def list_campaigns(session: AsyncSession, workspace_id: uuid.UUID) -> list[CampaignOut]:
    campaigns = list(
        await session.scalars(
            select(MarketingCampaign)
            .where(MarketingCampaign.workspace_id == workspace_id)
            .order_by(MarketingCampaign.id.desc())
        )
    )
    counts: dict[uuid.UUID, Counter[str]] = {campaign.id: Counter() for campaign in campaigns}
    if counts:
        status = case(
            (MarketingRecipient.bounce_type.is_not(None), "FAILED"), else_=EmailJob.status
        )
        rows = await session.execute(
            select(MarketingRecipient.campaign_id, status, func.count())
            .join(EmailJob, EmailJob.id == MarketingRecipient.job_id)
            .where(MarketingRecipient.campaign_id.in_(counts))
            .group_by(MarketingRecipient.campaign_id, status)
        )
        for campaign_id, status, count in rows:
            counts[campaign_id][status] = count
    engaged = await _engagement(session, list(counts))
    return [campaign_out(c, counts[c.id], engaged[c.id]) for c in campaigns]


async def create_campaign(
    session: AsyncSession, workspace_id: uuid.UUID, data: CampaignIn
) -> CampaignOut:
    template = await scoped_record(session, MarketingTemplate, workspace_id, data.template_id)
    await scoped_record(session, MarketingGroup, workspace_id, data.group_id)
    campaign = MarketingCampaign(
        workspace_id=workspace_id,
        **data.model_dump(),
        subject=template.subject,
        subjects=template.subjects,
        blocks=template.blocks,
    )
    session.add(campaign)
    await session.flush()
    await audit.record(
        session,
        entity_type="email_marketing_campaign",
        entity_id=campaign.id,
        action="created",
        after={"workspace_id": workspace_id, **data.model_dump()},
    )
    return campaign_out(campaign, Counter())


async def campaign_report(
    session: AsyncSession, workspace_id: uuid.UUID, campaign_id: uuid.UUID
) -> CampaignReport:
    campaign = await scoped_record(session, MarketingCampaign, workspace_id, campaign_id)
    rows = await session.execute(
        select(EmailJob.recipient, EmailJob.status, EmailJob.sent_at, MarketingRecipient)
        .join(MarketingRecipient, MarketingRecipient.job_id == EmailJob.id)
        .where(MarketingRecipient.campaign_id == campaign.id)
        .order_by(EmailJob.recipient)
    )
    recipients = [
        RecipientOut(
            email=email,
            status="FAILED" if r.bounce_type else status,
            sent_at=sent_at,
            opened_at=r.opened_at,
            open_count=r.open_count,
            clicked_at=r.clicked_at,
            click_count=r.click_count,
            bounce_type=r.bounce_type,
            bounce_detail=r.bounce_detail,
        )
        for email, status, sent_at, r in rows
    ]
    engaged = await _engagement(session, [campaign.id])
    return CampaignReport(
        campaign=campaign_out(
            campaign, Counter(row.status for row in recipients), engaged[campaign.id]
        ),
        recipients=recipients,
    )


async def queue_campaign(
    session: AsyncSession, workspace: MarketingWorkspace, campaign_id: uuid.UUID
) -> CampaignOut:
    campaign = await scoped_record(session, MarketingCampaign, workspace.id, campaign_id)
    if campaign.account_id is not None:
        raise Conflict("This campaign has already been queued.")
    account_id = workspace.smtp_account_id
    if account_id is None or await mail.marketing_account(session, account_id) is None:
        raise ValidationFailed("Assign an active SMTP account in Setup first.")
    leads = list(
        await session.scalars(
            select(MarketingLead)
            .join(MarketingGroupMember, MarketingGroupMember.lead_id == MarketingLead.id)
            .where(
                MarketingGroupMember.group_id == campaign.group_id,
                MarketingLead.workspace_id == workspace.id,
                MarketingLead.opted_in.is_(True),
                MarketingLead.unsubscribed.is_(False),
                MarketingLead.bounced_at.is_(None),
                ~manual_block_exists(),
            )
            .order_by(MarketingLead.id)
            .limit(MAX_RECIPIENTS + 1)
        )
    )
    if not leads:
        raise ValidationFailed("The selected group has no subscribed leads.")
    if len(leads) > MAX_RECIPIENTS:
        raise ValidationFailed(f"Use a group with at most {MAX_RECIPIENTS} subscribed leads.")
    remaining = max(0, DAILY_LIMIT - await daily_used(session, workspace.id))
    if len(leads) > remaining:
        raise ValidationFailed(
            f"Only {remaining} campaign emails remain in today's workspace quota."
        )
    campaign.subject = choice([campaign.subject, *campaign.subjects])
    campaign.account_id = account_id
    for lead in leads:
        job = await mail.queue_email(
            session,
            kind=EmailKind.MARKETING_CAMPAIGN,
            recipient=lead.email,
            task=TASK,
            subject=recipient_subject(campaign.subject, lead),
            account_id=account_id,
        )
        session.add(MarketingRecipient(campaign_id=campaign.id, lead_id=lead.id, job_id=job.id))
    await audit.record(
        session,
        entity_type="email_marketing_campaign",
        entity_id=campaign.id,
        action="queued",
        after={"workspace_id": workspace.id, "count": len(leads), "account_id": account_id},
    )
    return campaign_out(campaign, Counter({EmailJobStatus.QUEUED: len(leads)}))


async def unsubscribe(session: AsyncSession, token: uuid.UUID) -> None:
    lead = (
        await session.scalars(
            select(MarketingLead).where(MarketingLead.unsubscribe_token == token).with_for_update()
        )
    ).one_or_none()
    if lead is None or lead.unsubscribed:
        return
    lead.unsubscribed = True
    lead.opted_in = False
    await audit.record(
        session,
        entity_type="email_marketing_lead",
        entity_id=lead.id,
        action="unsubscribed",
        after={"workspace_id": lead.workspace_id},
    )


def recipient_subject(subject: str, lead: MarketingLead) -> str:
    return " ".join(personalize(subject, {"name": lead.name, "email": lead.email}).split())[:300]


DAILY_LIMIT = 500


async def daily_used(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        await session.scalar(
            select(func.count())
            .select_from(EmailJob)
            .join(MarketingRecipient, MarketingRecipient.job_id == EmailJob.id)
            .join(MarketingCampaign, MarketingCampaign.id == MarketingRecipient.campaign_id)
            .where(MarketingCampaign.workspace_id == workspace_id, EmailJob.queued_at >= today)
        )
        or 0
    )


async def period_report(
    session: AsyncSession, workspace_id: uuid.UUID, start: date, end: date
) -> PeriodReport:
    if end < start or (end - start).days > 365 or end == date.max:
        raise ValidationFailed("Select a reporting period of up to 366 days.")
    failed = or_(EmailJob.status == "FAILED", MarketingRecipient.bounce_type.is_not(None))
    row = (
        await session.execute(
            select(
                func.count().label("total"),
                func.count()
                .filter(EmailJob.status == "SENT", MarketingRecipient.bounce_type.is_(None))
                .label("sent"),
                func.count().filter(failed).label("failed"),
                func.count().filter(EmailJob.status.in_(("QUEUED", "SENDING"))).label("pending"),
                func.count().filter(EmailJob.status == "CANCELLED").label("cancelled"),
                func.count(MarketingRecipient.opened_at).label("opened"),
                func.coalesce(func.sum(MarketingRecipient.click_count), 0).label("clicks"),
            )
            .select_from(EmailJob)
            .join(MarketingRecipient, MarketingRecipient.job_id == EmailJob.id)
            .join(MarketingCampaign, MarketingCampaign.id == MarketingRecipient.campaign_id)
            .where(
                MarketingCampaign.workspace_id == workspace_id,
                EmailJob.queued_at >= datetime.combine(start, time.min, UTC),
                EmailJob.queued_at < datetime.combine(end + timedelta(days=1), time.min, UTC),
            )
        )
    ).one()
    used = await daily_used(session, workspace_id)
    return PeriodReport(
        **row._mapping,
        daily_limit=DAILY_LIMIT,
        daily_used=used,
        daily_remaining=max(0, DAILY_LIMIT - used),
    )
