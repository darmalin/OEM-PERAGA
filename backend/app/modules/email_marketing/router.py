import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.authorization import AuthContext, require
from app.core.db import get_session
from app.core.errors import NotFound, PermissionDenied, ValidationFailed
from app.modules.email_marketing import campaigns, rendering, service, tracking
from app.modules.email_marketing.models import MarketingCampaign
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
    SmtpConfig,
    SmtpSetup,
    TemplateBlock,
    TemplateIn,
    TemplateOut,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceUpdate,
)
from app.modules.mail import service as mail
from app.modules.mail.schemas import EmailAccountIn, EmailAccountOut

router = APIRouter(prefix="/email-marketing/workspaces", tags=["email-marketing"])
public_router = APIRouter(prefix="/public/email-marketing", tags=["email-marketing-public"])
Session = Annotated[AsyncSession, Depends(get_session, scope="function")]
Read = Annotated[AuthContext, Depends(require(service.READ))]
Manage = Annotated[AuthContext, Depends(require(service.MANAGE))]


@router.get("")
async def list_workspaces(session: Session, ctx: Read) -> list[WorkspaceOut]:
    return await service.list_workspaces(session, ctx)


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: uuid.UUID, session: Session, ctx: Read) -> WorkspaceOut:
    return await service.get_workspace(session, ctx, workspace_id)


@router.post("", status_code=201)
async def create_workspace(data: WorkspaceCreate, session: Session, ctx: Manage) -> WorkspaceOut:
    return await service.create_workspace(session, ctx, data)


@router.patch("/{workspace_id}")
async def update_workspace(
    workspace_id: uuid.UUID, data: WorkspaceUpdate, session: Session, ctx: Manage
) -> WorkspaceOut:
    return await service.update_workspace(session, ctx, workspace_id, data)


@router.get("/{workspace_id}/templates")
async def templates(workspace_id: uuid.UUID, session: Session, ctx: Read) -> list[TemplateOut]:
    await campaigns.workspace_for(session, ctx, workspace_id)
    return await campaigns.list_templates(session, workspace_id)


@router.post("/{workspace_id}/templates", status_code=201)
async def add_template(
    workspace_id: uuid.UUID, data: TemplateIn, session: Session, ctx: Manage
) -> TemplateOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.save_template(session, workspace_id, data, None)


@router.put("/{workspace_id}/templates/{template_id}")
async def update_template(
    workspace_id: uuid.UUID, template_id: uuid.UUID, data: TemplateIn, session: Session, ctx: Manage
) -> TemplateOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.save_template(session, workspace_id, data, template_id)


@router.get("/{workspace_id}/leads")
async def leads(
    workspace_id: uuid.UUID,
    session: Session,
    ctx: Read,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
) -> LeadsOut:
    await campaigns.workspace_for(session, ctx, workspace_id)
    return await campaigns.list_leads(session, workspace_id, page)


@router.post("/{workspace_id}/leads", status_code=201)
async def add_lead(
    workspace_id: uuid.UUID, data: LeadCreate, session: Session, ctx: Manage
) -> MarketingLeadOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.save_lead(session, workspace_id, data, None)


@router.put("/{workspace_id}/leads/{lead_id}")
async def update_lead(
    workspace_id: uuid.UUID, lead_id: uuid.UUID, data: LeadUpdate, session: Session, ctx: Manage
) -> MarketingLeadOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.save_lead(session, workspace_id, data, lead_id)


@router.get("/{workspace_id}/groups")
async def groups(workspace_id: uuid.UUID, session: Session, ctx: Read) -> list[GroupOut]:
    await campaigns.workspace_for(session, ctx, workspace_id)
    return await campaigns.group_counts(session, workspace_id)


@router.post("/{workspace_id}/groups", status_code=201)
async def add_group(
    workspace_id: uuid.UUID, data: GroupIn, session: Session, ctx: Manage
) -> GroupOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.create_group(session, workspace_id, data)


@router.get("/{workspace_id}/campaigns")
async def list_campaigns(workspace_id: uuid.UUID, session: Session, ctx: Read) -> list[CampaignOut]:
    await campaigns.workspace_for(session, ctx, workspace_id)
    return await campaigns.list_campaigns(session, workspace_id)


@router.post("/{workspace_id}/campaigns", status_code=201)
async def add_campaign(
    workspace_id: uuid.UUID, data: CampaignIn, session: Session, ctx: Manage
) -> CampaignOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.create_campaign(session, workspace_id, data)


@router.post("/{workspace_id}/campaigns/{campaign_id}/send", status_code=202)
async def send_campaign(
    workspace_id: uuid.UUID, campaign_id: uuid.UUID, session: Session, ctx: Manage
) -> CampaignOut:
    workspace = await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await campaigns.queue_campaign(session, workspace, campaign_id)


@router.get("/{workspace_id}/campaigns/{campaign_id}/report")
async def campaign_report(
    workspace_id: uuid.UUID, campaign_id: uuid.UUID, session: Session, ctx: Read
) -> CampaignReport:
    await campaigns.workspace_for(session, ctx, workspace_id)
    return await campaigns.campaign_report(session, workspace_id, campaign_id)


@router.get("/{workspace_id}/smtp")
async def smtp_setup(workspace_id: uuid.UUID, session: Session, ctx: Read) -> SmtpSetup:
    workspace = await campaigns.workspace_for(session, ctx, workspace_id)
    return SmtpSetup(
        account_id=workspace.smtp_account_id,
        accounts=await mail.list_accounts(session, ctx) if ctx.has_global(mail.MANAGE) else [],
    )


@router.post("/{workspace_id}/smtp/accounts", status_code=201)
async def create_smtp_account(
    workspace_id: uuid.UUID, data: EmailAccountIn, session: Session, ctx: Manage
) -> EmailAccountOut:
    await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    return await mail.create_account(session, ctx, data, marketing_only=True)


@router.put("/{workspace_id}/smtp")
async def assign_smtp(
    workspace_id: uuid.UUID, data: SmtpConfig, session: Session, ctx: Manage
) -> SmtpConfig:
    workspace = await campaigns.workspace_for(session, ctx, workspace_id, write=True)
    if not ctx.has_global(mail.MANAGE):
        raise PermissionDenied()
    if data.account_id and await mail.marketing_account(session, data.account_id) is None:
        raise ValidationFailed("Choose an active SMTP account.")
    before = workspace.smtp_account_id
    workspace.smtp_account_id = data.account_id
    await audit.record(
        session,
        entity_type="email_marketing_workspace",
        entity_id=workspace.id,
        action="smtp_updated",
        before={"account_id": before},
        after={"account_id": data.account_id},
    )
    return data


@public_router.get("/t/{token}/open.gif", include_in_schema=False)
async def track_open(token: uuid.UUID, session: Session) -> Response:
    await tracking.record_open(session, token)
    # Always the image, known token or not: a mail app shows nothing either way.
    return Response(
        tracking.PIXEL,
        media_type="image/gif",
        headers={"Cache-Control": "no-store, max-age=0", "Referrer-Policy": "no-referrer"},
    )


@public_router.get("/t/{token}/click/{number}", include_in_schema=False)
async def track_click(token: uuid.UUID, number: int, session: Session) -> Response:
    recipient = await tracking.record_click(session, token)
    campaign = await session.get(MarketingCampaign, recipient.campaign_id) if recipient else None
    links = (
        rendering.tracked_links([TemplateBlock.model_validate(b) for b in campaign.blocks])
        if campaign
        else []
    )
    if not 0 <= number < len(links):
        raise NotFound("Link not found.")
    return RedirectResponse(links[number], status_code=302, headers={"Cache-Control": "no-store"})


@public_router.get("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe_confirmation(token: uuid.UUID) -> HTMLResponse:
    return unsubscribe_page(
        "<h1>Unsubscribe from marketing emails</h1>"
        '<form method="post"><button type="submit">Unsubscribe</button></form>'
    )


@public_router.post("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe(token: uuid.UUID, session: Session) -> HTMLResponse:
    await campaigns.unsubscribe(session, token)
    return unsubscribe_page("<h1>Unsubscribe request processed</h1><p>You can close this page.</p>")


def unsubscribe_page(content: str) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Unsubscribe</title><main>{content}</main></html>",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": (
                "default-src 'none'; form-action 'self'; frame-ancestors 'none'"
            ),
        },
    )
