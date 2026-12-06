import asyncio
from contextlib import aclosing
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.core.email import MemorySender, OutgoingEmail, RecipientRejected, SmtpAccount
from app.core.excel import write_workbook
from app.core.outbox import OutboxEvent
from app.modules.email_marketing.models import MarketingLead
from app.modules.email_marketing.tasks import send_campaign_email
from tests.factories import RoleGrant, actor, make_edition, make_user

PATH = "/api/v1/email-marketing/workspaces"
PERMISSIONS = [
    "email_marketing.access",
    "email_marketing.workspace.read",
    "email_marketing.workspace.manage",
]


async def test_workspace_lifecycle_and_audit(client: AsyncClient) -> None:
    assert (await client.get(PATH)).status_code == 401
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    member = await make_user()
    edition = await make_edition()
    async with aclosing(admin):
        created = await admin.post(
            PATH,
            json={
                "name": " Indonesia Marketing ",
                "country": "Indonesia",
                "exhibition_id": str(edition.exhibition_id),
                "member_emails": [member.email.upper(), member.email],
            },
        )
        assert created.status_code == 201, created.text
        workspace = created.json()
        url = f"{PATH}/{workspace['id']}"
        assert workspace["name"] == "Indonesia Marketing"
        assert workspace["member_emails"] == [member.email]
        assert (await admin.get(url)).json() == workspace
        assert (await admin.get(PATH)).json()[0]["member_emails"] is None

        invalid = await admin.patch(url, json={"member_emails": ["unknown@example.test"]})
        assert invalid.status_code == 422
        assert (await admin.get(url)).json() == workspace
        assert (await admin.patch(url, json={"name": None})).status_code == 422
        csrf = admin.headers.pop("X-CSRF-Token")
        assert (await admin.patch(url, json={"name": "Blocked"})).status_code == 403
        admin.headers["X-CSRF-Token"] = csrf
        updated = await admin.patch(
            url, json={"name": "General Marketing", "exhibition_id": None, "member_emails": []}
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "General Marketing"
        assert updated.json()["exhibition_id"] is None
        assert updated.json()["member_emails"] == []
        audit = await admin.get(
            "/api/v1/audit-logs", params={"entity_type": "email_marketing_workspace"}
        )
        assert audit.status_code == 200, audit.text
        logs = [row for row in audit.json()["items"] if row["entity_id"] == workspace["id"]]
        assert [row["action"] for row in logs] == ["updated", "created"]


async def test_workspace_visibility_and_permissions() -> None:
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    _, denied = await actor(RoleGrant("EXHIBITION_ADMIN"))
    async with aclosing(admin), aclosing(denied):
        assert (await denied.get(PATH)).status_code == 403
        role = await admin.post(
            "/api/v1/roles",
            json={
                "code": "EMAIL_MARKETING_TEST",
                "name": "Marketing Test",
                "permissions": PERMISSIONS[:2],
            },
        )
        assert role.status_code == 201, role.text
        user, reader = await actor(RoleGrant("EMAIL_MARKETING_TEST"))
        edition = await make_edition()
        _, scoped = await actor(RoleGrant("EMAIL_MARKETING_TEST", edition_id=edition.id))
        async with aclosing(reader), aclosing(scoped):
            visible = await admin.post(
                PATH, json={"name": "Assigned", "member_emails": [user.email]}
            )
            hidden = await admin.post(PATH, json={"name": "Private"})
            assert visible.status_code == hidden.status_code == 201
            visible_id, hidden_id = visible.json()["id"], hidden.json()["id"]
            assert [item["id"] for item in (await reader.get(PATH)).json()] == [visible_id]
            assert (await reader.get(f"{PATH}/{visible_id}")).json()["member_emails"] is None
            assert (await reader.get(f"{PATH}/{hidden_id}")).status_code == 404
            assert (
                await reader.patch(f"{PATH}/{visible_id}", json={"name": "Blocked"})
            ).status_code == 403
            assert (await scoped.get(PATH)).status_code == 403
            assert (
                await admin.patch(f"{PATH}/{visible_id}", json={"member_emails": []})
            ).status_code == 200
            assert (await reader.get(PATH)).json() == []
            assert (await reader.get(f"{PATH}/{visible_id}")).status_code == 404


async def test_campaign_delivery_report_and_unsubscribe(
    client: AsyncClient, mailbox: MemorySender, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    async with aclosing(admin):
        workspace = await admin.post(PATH, json={"name": "Campaign workspace"})
        assert workspace.status_code == 201
        url = f"{PATH}/{workspace.json()['id']}"
        other = await admin.post(PATH, json={"name": "Different workspace"})
        other_url = f"{PATH}/{other.json()['id']}"
        template = await admin.post(
            f"{url}/templates",
            json={
                "name": "Welcome template",
                "subject": "Welcome {NAME}",
                "subjects": ["Hello {email}"],
                "blocks": [
                    {"kind": "heading", "text": "<Welcome>", "bold": True},
                    {"kind": "button", "text": "Visit", "url": "https://example.com/"},
                    {
                        "kind": "html",
                        "html": '<p>{NAME} {email}</p><script>bad</script><a href="https://example.net/">Read</a>',
                    },
                ],
            },
        )
        assert template.status_code == 201, template.text
        assert (
            await admin.post(
                f"{url}/templates",
                json={
                    "name": "Unsafe",
                    "subject": "Invalid",
                    "blocks": [{"kind": "button", "url": "javascript:alert(1)"}],
                },
            )
        ).status_code == 422
        group = await admin.post(f"{url}/groups", json={"name": "Newsletter"})
        assert group.status_code == 201
        group_id = group.json()["id"]
        for email, consent in [
            ("subscribed@example.test", True),
            ("stopped@example.test", True),
            ("no-consent@example.test", False),
            ("reject@example.test", True),
        ]:
            lead = await admin.post(
                f"{url}/leads",
                json={"name": email, "email": email, "opted_in": consent, "group_ids": [group_id]},
            )
            assert lead.status_code == 201, lead.text
        leads = (await admin.get(f"{url}/leads")).json()
        assert leads["total"] == leads["groups"][0]["count"] == 4

        body = {
            "name": "Welcome campaign",
            "template_id": template.json()["id"],
            "group_id": group_id,
        }
        assert (await admin.post(f"{other_url}/campaigns", json=body)).status_code == 404
        created = await admin.post(f"{url}/campaigns", json=body)
        assert created.status_code == 201, created.text
        campaign_url = f"{url}/campaigns/{created.json()['id']}"
        assert created.json()["status"] == "Draft"
        assert (await admin.post(f"{campaign_url}/send")).status_code == 422

        smtp = await admin.post(
            f"{url}/smtp/accounts",
            json={
                "name": "Marketing SMTP",
                "from_address": "sender@example.test",
                "host": "smtp.example.test",
                "port": 587,
                "username": "ems",
                "password": "smtp-test",
            },
        )
        assert smtp.status_code == 201, smtp.text
        account = smtp.json()
        assert account["marketing_only"] and not account["is_default"]
        assert account["has_password"] and "password" not in account
        assert (
            await admin.post(f"/api/v1/email-accounts/{account['id']}/default")
        ).status_code == 422
        assert (await admin.get("/api/v1/email-accounts/choices")).json() == []
        assert (
            await admin.put(f"{url}/smtp", json={"account_id": account["id"]})
        ).status_code == 200

        attempts = await asyncio.gather(
            admin.post(f"{campaign_url}/send"), admin.post(f"{campaign_url}/send")
        )
        assert sorted(response.status_code for response in attempts) == [202, 409]
        queued = next(response.json() for response in attempts if response.status_code == 202)
        assert queued["total"] == queued["pending"] == 3

        async with get_sessionmaker()() as session:
            token = await session.scalar(
                select(MarketingLead.unsubscribe_token).where(
                    MarketingLead.email == "stopped@example.test"
                )
            )
            event_ids = list(
                await session.scalars(
                    select(OutboxEvent.id).where(
                        OutboxEvent.event_type == "mail.marketing_campaign"
                    )
                )
            )
        unsubscribe_url = f"/api/v1/public/email-marketing/unsubscribe/{token}"
        assert (await client.get(unsubscribe_url)).status_code == 200
        assert (await client.post(unsubscribe_url)).status_code == 200
        original_send = mailbox.send

        def send(email: OutgoingEmail, account: SmtpAccount | None = None) -> str:
            if email.to == "reject@example.test":
                raise RecipientRejected("Recipient refused (550)")
            return original_send(email, account)

        monkeypatch.setattr(mailbox, "send", send)
        assert len(event_ids) == 3
        results = [await send_campaign_email(event_id) for event_id in event_ids]
        assert sorted(result for result in results if result is not None) == [
            "CANCELLED",
            "FAILED",
            "SENT",
        ]
        assert await send_campaign_email(event_ids[0]) is None
        assert len(mailbox.outbox) == 1
        assert mailbox.outbox[0].to == "subscribed@example.test"
        assert "&lt;Welcome&gt;" in mailbox.outbox[0].html
        assert "Unsubscribe" in mailbox.outbox[0].html
        assert "<p>subscribed@example.test subscribed@example.test</p>" in mailbox.outbox[0].html
        assert "<script>" not in mailbox.outbox[0].html
        assert mailbox.outbox[0].subject in (
            "Welcome subscribed@example.test",
            "Hello subscribed@example.test",
        )
        blocked = await admin.get(f"{url}/blocked-emails")
        assert [item["email"] for item in blocked.json()] == ["reject@example.test"]
        today = datetime.now(UTC).date().isoformat()
        period = await admin.get(f"{url}/period-report", params={"start": today, "end": today})
        assert period.status_code == 200, period.text
        stats = period.json()
        assert (stats["total"], stats["sent"], stats["failed"], stats["daily_remaining"]) == (
            3,
            1,
            1,
            497,
        )
        block_path = f"{url}/blocked-emails"
        assert (
            await admin.post(block_path, json={"email": "Subscribed@example.test"})
        ).status_code == 204
        workbook = write_workbook(
            [
                (
                    "Blocks",
                    ["email"],
                    [
                        ["new-block@example.test"],
                        ["NEW-BLOCK@example.test"],
                        ["bad"],
                    ],
                )
            ]
        )
        uploaded = await admin.post(
            f"{block_path}/import", files={"file": ("blocked.xlsx", workbook)}
        )
        assert uploaded.status_code == 200, uploaded.text
        assert (
            uploaded.json()["added"]
            == uploaded.json()["invalid"]
            == uploaded.json()["duplicates"]
            == 1
        )
        listed = (await admin.get(block_path)).json()
        assert {row["email"] for row in listed} == {
            "subscribed@example.test",
            "reject@example.test",
            "new-block@example.test",
        }
        next_campaign = await admin.post(f"{url}/campaigns", json=body)
        next_url = f"{url}/campaigns/{next_campaign.json()['id']}/send"
        assert (await admin.post(next_url)).status_code == 422
        assert (
            await admin.delete(block_path, params={"email": "subscribed@example.test"})
        ).status_code == 204
        next_send = await admin.post(next_url)
        assert next_send.json()["total"] == 1
        assert (
            await admin.post(block_path, json={"email": "subscribed@example.test"})
        ).status_code == 204
        async with get_sessionmaker()() as session:
            next_event = await session.scalar(
                select(OutboxEvent.id)
                .where(OutboxEvent.event_type == "mail.marketing_campaign")
                .order_by(OutboxEvent.id.desc())
                .limit(1)
            )
        assert next_event is not None
        assert await send_campaign_email(next_event) == "CANCELLED"
        assert len(mailbox.outbox) == 1
        assert (
            await admin.delete(block_path, params={"email": "reject@example.test"})
        ).status_code == 204
        assert "reject@example.test" not in {
            row["email"] for row in (await admin.get(block_path)).json()
        }
        report = (await admin.get(f"{campaign_url}/report")).json()
        summary = report["campaign"]
        assert (summary["sent"], summary["cancelled"], summary["pending"]) == (1, 1, 0)
        assert summary["status"] == "Completed with failures"
        assert [item["status"] for item in report["recipients"]] == ["FAILED", "CANCELLED", "SENT"]


async def test_contact_files_import_and_group_export() -> None:
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    async with aclosing(admin):
        workspace = await admin.post(PATH, json={"name": "Contact imports"})
        url = f"{PATH}/{workspace.json()['id']}"
        group = await admin.post(f"{url}/groups", json={"name": "Newsletter"})
        group_id = group.json()["id"]
        csv_data = (
            b"email,name\nReader@example.test,Reader\nreader@example.test,Duplicate\nbad,Invalid\n"
        )
        result = await admin.post(
            f"{url}/leads/import",
            files={"file": ("contacts.csv", csv_data, "text/csv")},
            data={"group_id": group_id},
        )
        assert result.status_code == 200, result.text
        assert result.json() == {
            "created": 1,
            "existing": 0,
            "duplicates": 1,
            "invalid": 1,
            "added_to_group": 1,
            "issues": [
                {"row": 4, "message": "Enter a valid email and a name up to 160 characters."}
            ],
        }
        workbook = write_workbook(
            [
                (
                    "Contacts",
                    ["email", "name"],
                    [
                        ["reader@example.test", "Renamed"],
                        ["second@example.test", "Second"],
                    ],
                )
            ]
        )
        repeat = await admin.post(
            f"{url}/leads/import",
            files={"file": ("contacts.xlsx", workbook)},
            data={"opted_in": "true"},
        )
        assert repeat.status_code == 200, repeat.text
        assert repeat.json()["existing"] == repeat.json()["created"] == 1
        export = await admin.get(f"{url}/leads/export", params={"group_id": group_id})
        assert export.status_code == 200, export.text
        assert export.content.decode("utf-8-sig").splitlines() == [
            "email,name,status",
            "reader@example.test,Reader,No consent",
        ]
        all_contacts = await admin.get(f"{url}/leads/export")
        assert "second@example.test,Second,Subscribed" in all_contacts.text

        other = await admin.post(PATH, json={"name": "Other workspace"})
        other_url = f"{PATH}/{other.json()['id']}"
        assert (
            await admin.get(f"{other_url}/leads/export", params={"group_id": group_id})
        ).status_code == 404
        rejected = await admin.post(
            f"{other_url}/leads/import",
            files={"file": ("contacts.csv", b"email\nother@example.test\n")},
            data={"group_id": group_id},
        )
        assert rejected.status_code == 404
        assert (await admin.get(f"{other_url}/leads")).json()["total"] == 0
