"""Opens, clicks and bounces of campaign emails (owner request 2026-11-26).

Opens come from a 1x1 image and are an estimate: mail apps that load images by themselves
(Apple Mail) count as opened, and readers who block images do not. Clicks go through a redirect
to one of the campaign's own links, so the endpoint can never send anyone elsewhere. A click also
counts as an open.

Bounces are read from the SMTP account's own mailbox over IMAP: cPanel (Exim) returns a delivery
report to the sender address, with the original Message-ID inside, which matches the
provider_message_id stored when the email was sent. Spam reports never reach the sender with
cPanel, so there is no spam status.
"""

import email
import imaplib
import re
import ssl
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import Message

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.email import SmtpAccount
from app.modules.email_marketing.models import MarketingLead, MarketingRecipient
from app.modules.mail.models import EmailJob

logger = structlog.get_logger("email_marketing.bounces")

# A transparent 1x1 GIF.
PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b"
)
# Bounce senders, as cPanel's Exim and other servers sign them.
_BOUNCE_FROM = ("mailer-daemon", "postmaster")
_MESSAGE_ID = re.compile(r"^message-id:\s*(<[^>\s]+>)", re.IGNORECASE | re.MULTILINE)
_STATUS = re.compile(r"^status:\s*([245])\.\d{1,3}\.\d{1,3}", re.IGNORECASE | re.MULTILINE)
_ACTION = re.compile(r"^action:\s*(\w+)", re.IGNORECASE | re.MULTILINE)
_DIAGNOSTIC = re.compile(r"^diagnostic-code:\s*(.+)$", re.IGNORECASE | re.MULTILINE)


async def record_open(session: AsyncSession, token: uuid.UUID) -> bool:
    now = datetime.now(UTC)
    result = await session.execute(
        update(MarketingRecipient)
        .where(MarketingRecipient.track_token == token)
        .values(
            opened_at=func.coalesce(MarketingRecipient.opened_at, now),
            open_count=MarketingRecipient.open_count + 1,
        )
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def record_click(session: AsyncSession, token: uuid.UUID) -> MarketingRecipient | None:
    now = datetime.now(UTC)
    recipient = await session.scalar(
        select(MarketingRecipient).where(MarketingRecipient.track_token == token).with_for_update()
    )
    if recipient is None:
        return None
    recipient.opened_at = recipient.opened_at or now
    recipient.clicked_at = recipient.clicked_at or now
    recipient.click_count += 1
    return recipient


@dataclass(frozen=True)
class Bounce:
    message_ids: tuple[str, ...]  # of the email that bounced
    hard: bool
    detail: str


def _text_of(msg: Message) -> str:
    """Every text part, headers included for the embedded original, as one string."""
    chunks = []
    for part in msg.walk():
        kind = part.get_content_type()
        if kind == "message/rfc822":
            payload = part.get_payload()
            inner = payload[0] if isinstance(payload, list) and payload else None
            if isinstance(inner, Message):
                chunks.append(inner.as_string())
        elif part.get_content_maintype() == "text" or kind in (
            "message/delivery-status",
            "text/rfc822-headers",
        ):
            raw = part.get_payload(decode=True)
            if isinstance(raw, bytes):
                chunks.append(raw.decode(part.get_content_charset() or "utf-8", "replace"))
            elif kind == "message/delivery-status":
                # Parsed into header blocks by the email package.
                chunks.extend(str(block) for block in part.get_payload() or [])
    return "\n".join(chunks)


def parse_bounce(raw: bytes) -> Bounce | None:
    """A delivery failure report, or None for any other mail (and for delay warnings)."""
    msg = email.message_from_bytes(raw, policy=policy.compat32)
    sender = (msg.get("From") or "").lower()
    report = msg.get_content_type() == "multipart/report"
    if not report and not any(name in sender for name in _BOUNCE_FROM):
        return None
    body = _text_of(msg)
    actions = {a.lower() for a in _ACTION.findall(body)}
    if actions and actions <= {"delayed", "relayed", "delivered", "expanded"}:
        return None  # a warning or a success notice, not a failure
    own = (msg.get("Message-ID") or "").strip()
    ids = tuple(dict.fromkeys(i for i in _MESSAGE_ID.findall(body) if i != own))
    if not ids:
        return None
    statuses = _STATUS.findall(body)
    hard = "5" in statuses or not statuses  # no status: an old-style failure notice
    diagnostic = _DIAGNOSTIC.search(body)
    detail = (diagnostic.group(1) if diagnostic else msg.get("Subject") or "Bounced").strip()
    return Bounce(message_ids=ids, hard=hard, detail=detail[:300])


async def record_bounce(session: AsyncSession, bounce: Bounce) -> bool:
    """Mark the campaign recipient the report is about; False when it is not a campaign email."""
    row = (
        await session.execute(
            select(MarketingRecipient, MarketingLead)
            .join(EmailJob, EmailJob.id == MarketingRecipient.job_id)
            .join(MarketingLead, MarketingLead.id == MarketingRecipient.lead_id)
            .where(EmailJob.provider_message_id.in_(bounce.message_ids))
            .with_for_update(of=MarketingRecipient)
        )
    ).first()
    if row is None:
        return False
    recipient, lead = row
    now = datetime.now(UTC)
    if recipient.bounce_type != "HARD":  # a later soft report never downgrades a hard one
        recipient.bounce_type = "HARD" if bounce.hard else "SOFT"
        recipient.bounce_detail = bounce.detail
        recipient.bounced_at = now
    if bounce.hard and lead.bounced_at is None:
        lead.bounced_at = now
    return True


def _imap(account: SmtpAccount) -> imaplib.IMAP4_SSL:
    s = get_settings()
    box = imaplib.IMAP4_SSL(
        account.host,
        s.marketing_bounce_imap_port,
        ssl_context=ssl.create_default_context(),
        timeout=30,
    )
    box.login(account.username or account.from_address, account.password)
    box.select("INBOX")
    return box


def fetch_bounces(account: SmtpAccount) -> list[tuple[bytes, bytes]]:
    """(uid, raw) of unread bounce-like mail of the last week. Nothing is marked read here."""
    since = (datetime.now(UTC) - timedelta(days=7)).strftime("%d-%b-%Y")
    box = _imap(account)
    try:
        found: list[bytes] = []
        for sender in _BOUNCE_FROM:
            status, data = box.uid("SEARCH", "UNSEEN", "SINCE", since, "FROM", sender)
            if status == "OK" and data and data[0]:
                found.extend(data[0].split())
        messages = []
        for uid in dict.fromkeys(found):
            status, data = box.uid("FETCH", uid.decode(), "(BODY.PEEK[])")
            part = data[0] if status == "OK" and data else None
            if isinstance(part, tuple) and isinstance(part[1], bytes):
                messages.append((uid, part[1]))
        return messages
    finally:
        box.logout()


def mark_read(account: SmtpAccount, uids: list[bytes]) -> None:
    """Only the reports that matched a campaign email; other mail stays as it was."""
    if not uids:
        return
    box = _imap(account)
    try:
        box.uid("STORE", b",".join(uids).decode(), "+FLAGS", r"(\Seen)")
    finally:
        box.logout()
