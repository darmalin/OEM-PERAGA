import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import outbox
from app.core.config import get_settings
from app.core.db import task_session
from app.core.email import OutgoingEmail, TransientEmailError
from app.modules.email_marketing import rendering, tracking
from app.modules.email_marketing.campaigns import TASK
from app.modules.email_marketing.models import (
    MarketingBlockedAddress,
    MarketingCampaign,
    MarketingLead,
    MarketingRecipient,
    MarketingWorkspace,
)
from app.modules.email_marketing.schemas import TemplateBlock
from app.modules.mail import service as mail
from app.modules.mail import tasks as delivery
from app.modules.mail.rules import EmailEvent, EmailJobStatus
from app.worker import celery_app, run_async

logger = structlog.get_logger("email_marketing.tasks")
BOUNCES_TASK = "email_marketing.collect_bounces"


async def send_campaign_email(event_id: uuid.UUID, *, final_attempt: bool = False) -> str | None:
    async with task_session() as session:
        event = await outbox.get_event(session, event_id)
        if event is None:
            return None
        job_id = uuid.UUID(event.payload["email_job_id"])
        # The connection is held through SMTP and released when task_session exits.
        lock = await session.scalar(
            text("SELECT pg_try_advisory_lock(hashtextextended(:job_id, 0))"),
            {"job_id": str(job_id)},
        )
        if not lock:
            return None
        found = await delivery.job_for_event(session, event_id)
        if found is None:
            return None
        job, _ = found
        row = (
            await session.execute(
                select(MarketingCampaign, MarketingLead)
                .join(MarketingRecipient, MarketingRecipient.campaign_id == MarketingCampaign.id)
                .join(MarketingLead, MarketingLead.id == MarketingRecipient.lead_id)
                .where(MarketingRecipient.job_id == job.id)
            )
        ).one_or_none()
        if row is None:
            await mail.record_result(
                session,
                job,
                EmailJobStatus.FAILED,
                EmailEvent.FAILED,
                detail="Recipient snapshot unavailable.",
            )
            await session.commit()
            return EmailJobStatus.FAILED
        campaign, lead = row
        # Serialize sends to the same lead so a queued campaign sees a prior rejection.
        await session.execute(
            text("SELECT pg_advisory_lock(hashtextextended(:lead_id, 1))"),
            {"lead_id": str(lead.id)},
        )
        await session.refresh(lead)
        manual_block = await session.get(MarketingBlockedAddress, (lead.workspace_id, lead.email))
        if lead.bounced_at is not None or manual_block is not None:
            await mail.record_result(
                session,
                job,
                EmailJobStatus.CANCELLED,
                EmailEvent.CANCELLED,
                detail="Recipient address is blocked.",
            )
            await session.commit()
            return EmailJobStatus.CANCELLED
        if not lead.opted_in or lead.unsubscribed:
            await mail.record_result(
                session,
                job,
                EmailJobStatus.CANCELLED,
                EmailEvent.CANCELLED,
                detail="Recipient no longer subscribed.",
            )
            await session.commit()
            return EmailJobStatus.CANCELLED
        smtp = await mail.marketing_account(session, job.account_id)
        if smtp is None:
            await mail.record_result(
                session,
                job,
                EmailJobStatus.FAILED,
                EmailEvent.FAILED,
                detail="SMTP account inactive or unavailable.",
            )
            await session.commit()
            return EmailJobStatus.FAILED
        base = get_settings().public_base_url.rstrip("/")
        public = f"{base}/api/v1/public/email-marketing"
        recipient = await session.scalar(
            select(MarketingRecipient).where(MarketingRecipient.job_id == job.id)
        )
        assert recipient is not None  # noqa: S101 - found in the join above
        html, plain = rendering.render(
            [TemplateBlock.model_validate(block) for block in campaign.blocks],
            f"{public}/unsubscribe/{lead.unsubscribe_token}",
            rendering.Tracking(f"{public}/t/{recipient.track_token}"),
            fields={"name": lead.name, "email": job.recipient},
        )
        email = OutgoingEmail(
            to=job.recipient, subject=job.subject or campaign.subject, html=html, text=plain
        )
        await mail.begin_attempt(session, job, smtp=smtp)
        await session.commit()

        async def block_recipient(db: AsyncSession) -> None:
            await db.execute(
                update(MarketingLead)
                .where(MarketingLead.id == lead.id, MarketingLead.bounced_at.is_(None))
                .values(bounced_at=datetime.now(UTC))
            )

        return await delivery.deliver(
            job_id, email, smtp, final_attempt=final_attempt, on_rejected=block_recipient
        )


@celery_app.task(bind=True, name=TASK, max_retries=delivery.MAX_RETRIES, rate_limit="30/m")
def deliver_campaign(self: Any, event_id: str) -> str | None:
    try:
        return run_async(
            send_campaign_email(
                uuid.UUID(event_id),
                final_attempt=self.request.retries >= delivery.MAX_RETRIES,
            )
        )
    except TransientEmailError as exc:
        raise self.retry(exc=exc, countdown=delivery.retry_countdown(self.request.retries)) from exc


async def collect_bounces() -> int:
    """Read bounce reports from every SMTP account a workspace sends with; returns how many
    matched a campaign email. An account that fails is logged and skipped."""
    if not get_settings().marketing_bounce_check:
        return 0
    async with task_session() as session:
        ids = set(
            await session.scalars(
                select(MarketingWorkspace.smtp_account_id).where(
                    MarketingWorkspace.smtp_account_id.is_not(None)
                )
            )
        )
        accounts = [account for i in ids if (account := await mail.marketing_account(session, i))]
    matched = 0
    for account in accounts:
        try:
            messages = await asyncio.to_thread(tracking.fetch_bounces, account)
        except Exception as exc:  # one mailbox failing must not stop the rest
            logger.warning("bounce mailbox unreadable", host=account.host, error=type(exc).__name__)
            continue
        read: list[bytes] = []
        async with task_session() as session:
            for uid, raw in messages:
                bounce = tracking.parse_bounce(raw)
                if bounce is not None and await tracking.record_bounce(session, bounce):
                    read.append(uid)
            await session.commit()
        try:
            await asyncio.to_thread(tracking.mark_read, account, read)
        except Exception as exc:  # recorded already; reading a report twice is harmless
            logger.warning(
                "bounce mailbox not updated", host=account.host, error=type(exc).__name__
            )
        matched += len(read)
    return matched


@celery_app.task(name=BOUNCES_TASK)
def collect_bounces_task() -> int:
    return run_async(collect_bounces())
