import uuid
from typing import Any

from sqlalchemy import select, text

from app.core import outbox
from app.core.config import get_settings
from app.core.db import task_session
from app.core.email import OutgoingEmail, TransientEmailError
from app.modules.email_marketing import rendering
from app.modules.email_marketing.campaigns import TASK
from app.modules.email_marketing.models import MarketingCampaign, MarketingLead, MarketingRecipient
from app.modules.email_marketing.schemas import TemplateBlock
from app.modules.mail import service as mail
from app.modules.mail import tasks as delivery
from app.modules.mail.rules import EmailEvent, EmailJobStatus
from app.worker import celery_app, run_async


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
        url = f"{base}/api/v1/public/email-marketing/unsubscribe/{lead.unsubscribe_token}"
        html, plain = rendering.render(
            [TemplateBlock.model_validate(block) for block in campaign.blocks], url
        )
        email = OutgoingEmail(to=job.recipient, subject=campaign.subject, html=html, text=plain)
        await mail.begin_attempt(session, job, smtp=smtp)
        await session.commit()
        return await delivery.deliver(job_id, email, smtp, final_attempt=final_attempt)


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
