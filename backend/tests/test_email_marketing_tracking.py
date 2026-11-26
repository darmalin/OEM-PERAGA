"""Opens, clicks and bounces of campaign emails (owner request 2026-11-26)."""

import re
from contextlib import aclosing
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.core.email import MemorySender, SmtpAccount
from app.core.outbox import OutboxEvent
from app.modules.email_marketing import tasks, tracking
from app.modules.email_marketing.models import MarketingLead, MarketingRecipient
from app.modules.email_marketing.rendering import Tracking, render, tracked_links
from app.modules.email_marketing.schemas import TemplateBlock
from app.modules.email_marketing.tasks import send_campaign_email
from tests.factories import RoleGrant, actor

PATH = "/api/v1/email-marketing/workspaces"
PUBLIC = "/api/v1/public/email-marketing"
BLOCKS = [
    {"kind": "heading", "text": "Welcome"},
    {"kind": "button", "text": "Visit", "url": "https://example.com/visit"},
    {
        "kind": "artwork",
        "cells": [
            {"src": "https://example.com/a.png", "width": 300, "href": "https://example.com/a"},
            {"src": "https://example.com/u.png", "width": 300, "unsubscribe": True},
        ],
    },
]


def dsn(message_id: str, status: str = "5.1.1", action: str = "failed") -> bytes:
    """A delivery report as cPanel's Exim sends it."""
    return f"""From: Mail Delivery System <Mailer-Daemon@mail.example.test>
To: sender@example.test
Subject: Mail delivery failed: returning message to sender
Message-ID: <bounce-1@mail.example.test>
MIME-Version: 1.0
Content-Type: multipart/report; report-type=delivery-status; boundary="b1"

--b1
Content-Type: text/plain; charset=us-ascii

This message was created automatically by mail delivery software.

--b1
Content-Type: message/delivery-status

Reporting-MTA: dns; mail.example.test

Action: {action}
Final-Recipient: rfc822;gone@example.test
Status: {status}
Diagnostic-Code: smtp; 550 5.1.1 User unknown

--b1
Content-Type: text/rfc822-headers

From: sender@example.test
To: gone@example.test
Subject: Welcome
Message-ID: {message_id}

--b1--
""".encode()


def test_links_are_numbered_and_unsubscribe_is_not_tracked() -> None:
    blocks = [TemplateBlock.model_validate(b) for b in BLOCKS]
    html, text = render(blocks, "https://ems.test/unsubscribe/u", Tracking("https://ems.test/t/x"))
    assert 'href="https://ems.test/t/x/click/0"' in html
    assert 'href="https://ems.test/t/x/click/1"' in html
    assert 'href="https://ems.test/unsubscribe/u"' in html
    assert 'src="https://ems.test/t/x/open.gif"' in html
    assert "https://example.com/visit" not in html
    assert "https://ems.test/t/x/click/0" in text
    assert tracked_links(blocks) == ["https://example.com/visit", "https://example.com/a"]
    # Without tracking the email is as before: original links and no pixel.
    plain_html, _ = render(blocks, "https://ems.test/unsubscribe/u")
    assert "https://example.com/visit" in plain_html and "open.gif" not in plain_html


def test_parse_bounce() -> None:
    hard = tracking.parse_bounce(dsn("<memory-1@ems.test>"))
    assert hard is not None
    assert (hard.message_ids, hard.hard) == (("<memory-1@ems.test>",), True)
    assert "User unknown" in hard.detail
    soft = tracking.parse_bounce(dsn("<memory-1@ems.test>", status="4.2.2"))
    assert soft is not None and not soft.hard
    assert tracking.parse_bounce(dsn("<memory-1@ems.test>", "4.4.7", "delayed")) is None
    ordinary = b"From: someone@example.test\r\nSubject: Hello\r\n\r\nMessage-ID: <x@y>\r\n"
    assert tracking.parse_bounce(ordinary) is None


async def _sent_campaign(admin: AsyncClient) -> tuple[str, list[str]]:
    """A campaign sent to two leads; returns its URL and the message IDs in send order."""
    workspace = (await admin.post(PATH, json={"name": "Tracking workspace"})).json()
    url = f"{PATH}/{workspace['id']}"
    template = await admin.post(
        f"{url}/templates", json={"name": "T", "subject": "Welcome", "blocks": BLOCKS}
    )
    group = (await admin.post(f"{url}/groups", json={"name": "All"})).json()
    for email in ("reader@example.test", "gone@example.test"):
        r = await admin.post(
            f"{url}/leads",
            json={"name": email, "email": email, "opted_in": True, "group_ids": [group["id"]]},
        )
        assert r.status_code == 201, r.text
    smtp = await admin.post(
        f"{url}/smtp/accounts",
        json={
            "name": "Campaign SMTP",
            "from_address": "sender@example.test",
            "host": "mail.example.test",
            "port": 587,
            "username": "sender@example.test",
            "password": "smtp-test",
        },
    )
    await admin.put(f"{url}/smtp", json={"account_id": smtp.json()["id"]})
    body = {"name": "C", "template_id": template.json()["id"], "group_id": group["id"]}
    campaign = (await admin.post(f"{url}/campaigns", json=body)).json()
    campaign_url = f"{url}/campaigns/{campaign['id']}"
    assert (await admin.post(f"{campaign_url}/send")).status_code == 202
    async with get_sessionmaker()() as session:
        events = list(
            await session.scalars(
                select(OutboxEvent.id).where(OutboxEvent.event_type == "mail.marketing_campaign")
            )
        )
    for event_id in events:
        assert await send_campaign_email(event_id) == "SENT"
    return campaign_url, [f"<memory-{n}@ems.test>" for n in range(1, len(events) + 1)]


def _token(html: str) -> str:
    match = re.search(r"/t/([0-9a-f-]{36})/open\.gif", html)
    assert match
    return match.group(1)


async def test_opens_clicks_and_report(client: AsyncClient, mailbox: MemorySender) -> None:
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    async with aclosing(admin):
        campaign_url, _ = await _sent_campaign(admin)
        reader = next(m for m in mailbox.outbox if m.to == "reader@example.test")
        token = _token(reader.html)

        pixel = await client.get(f"{PUBLIC}/t/{token}/open.gif")
        assert (pixel.status_code, pixel.headers["content-type"]) == (200, "image/gif")
        await client.get(f"{PUBLIC}/t/{token}/open.gif")
        click = await client.get(f"{PUBLIC}/t/{token}/click/1")
        assert (click.status_code, click.headers["location"]) == (302, "https://example.com/a")
        assert (await client.get(f"{PUBLIC}/t/{token}/click/2")).status_code == 404
        unknown = "00000000-0000-4000-8000-000000000000"
        assert (await client.get(f"{PUBLIC}/t/{unknown}/open.gif")).status_code == 200
        assert (await client.get(f"{PUBLIC}/t/{unknown}/click/0")).status_code == 404

        report = (await admin.get(f"{campaign_url}/report")).json()
        assert (report["campaign"]["opened"], report["campaign"]["clicked"]) == (1, 1)
        row = next(r for r in report["recipients"] if r["email"] == "reader@example.test")
        assert (row["open_count"], row["click_count"]) == (2, 1)
        assert row["opened_at"] and row["clicked_at"]


async def test_bounces_from_the_mailbox_stop_later_sends(
    mailbox: MemorySender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    async with aclosing(admin):
        campaign_url, ids = await _sent_campaign(admin)
        gone = ids[[m.to for m in mailbox.outbox].index("gone@example.test")]
        marked: list[list[bytes]] = []

        def fetch(_: SmtpAccount) -> list[tuple[bytes, Any]]:
            other = b"From: postmaster@example.test\r\nSubject: Hi\r\n\r\nnothing here\r\n"
            return [(b"7", dsn(gone)), (b"8", other)]

        monkeypatch.setattr(tracking, "fetch_bounces", fetch)
        monkeypatch.setattr(tracking, "mark_read", lambda _, uids: marked.append(uids))
        assert await tasks.collect_bounces() == 1
        assert marked == [[b"7"]]  # only the matched report is marked read

        report = (await admin.get(f"{campaign_url}/report")).json()
        assert report["campaign"]["bounced"] == 1
        row = next(r for r in report["recipients"] if r["email"] == "gone@example.test")
        assert row["bounce_type"] == "HARD" and "User unknown" in row["bounce_detail"]
        async with get_sessionmaker()() as session:
            lead = await session.scalar(
                select(MarketingLead).where(MarketingLead.email == "gone@example.test")
            )
            assert lead is not None and lead.bounced_at is not None
            soft = tracking.Bounce(message_ids=(gone,), hard=False, detail="Mailbox full")
            assert await tracking.record_bounce(session, soft)
            recipient = await session.scalar(
                select(MarketingRecipient).where(MarketingRecipient.lead_id == lead.id)
            )
            assert recipient is not None and recipient.bounce_type == "HARD"  # not downgraded
