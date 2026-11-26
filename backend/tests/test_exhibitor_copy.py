"""Copying exhibitor leads to another edition, the WON stage, and a past edition's order forms in
the portal (owner request 2026-11-26)."""

import uuid

from httpx import AsyncClient, Response
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.modules.exhibitions.models import Edition
from app.modules.exhibitors.models import ExhibitorLead
from tests.factories import RoleGrant, actor, make_edition
from tests.test_exhibitor_leads import admin_for, create, move
from tests.test_exhibitor_portal import PORTAL, accept, exhibitor, token_of

LEADS = "/api/v1/exhibitor-leads"


async def copy(
    client: AsyncClient, source: Edition, target: Edition, lead_ids: list[str] | None
) -> Response:
    body = {"source_edition_id": str(source.id), "edition_id": str(target.id)}
    return await client.post(
        f"{LEADS}/copy", json=body if lead_ids is None else body | {"lead_ids": lead_ids}
    )


async def test_copy_all_leads_starts_them_again() -> None:
    last_year = await make_edition(exhibition_code="ALL", year=2027)
    this_year = await make_edition(exhibition_code="ALL", year=2028)
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    converted = await exhibitor(admin, last_year)
    won = (await move(admin, converted["lead"], "WON")).json()
    lost = (await create(admin, last_year, email="lost-001@example.test")).json()
    await move(admin, lost, "LOST", lost_reason="No budget this year")
    await create(admin, last_year, email="new-001@example.test")

    r = await copy(admin, last_year, this_year, None)
    assert r.status_code == 200, r.text
    assert r.json() == {"copied": 3, "skipped": []}
    async with get_sessionmaker()() as session:
        stages = (
            await session.scalars(
                select(ExhibitorLead.stage).where(ExhibitorLead.edition_id == this_year.id)
            )
        ).all()
    assert sorted(stages) == ["LEAD", "LEAD", "LEAD"]
    assert won["stage"] == "WON"


async def test_won_is_final_and_still_an_exhibitor() -> None:
    edition = await make_edition()
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    converted = await exhibitor(admin, edition)
    portal, _ = await accept(token_of(converted["invitation"]))

    won = await move(admin, converted["lead"], "WON")
    assert won.status_code == 200, won.text
    assert (won.json()["stage"], won.json()["booth_code"]) == ("WON", "A01")
    me = (await portal.get(f"{PORTAL}/auth/me")).json()
    assert [e["exhibitor_lead_id"] for e in me["exhibitors"]] == [won.json()["id"]]

    back = await move(admin, won.json(), "EXHIBITOR")
    assert back.json()["stage"] == "EXHIBITOR"
    # EXHIBITOR is reached by Convert, not by a stage change.
    lead = (await create(admin, edition, email="opp-001@example.test")).json()
    lead = (await move(admin, lead, "OPPORTUNITY")).json()
    r = await move(admin, lead, "EXHIBITOR")
    assert r.json()["error"]["code"] == "INVALID_STAGE_TRANSITION"
    assert (await move(admin, lead, "WON")).json()["error"]["code"] == "INVALID_STAGE_TRANSITION"


async def test_copy_takes_the_company_not_the_sale() -> None:
    last_year = await make_edition(exhibition_code="CPY", year=2027)
    this_year = await make_edition(exhibition_code="CPY", year=2028)
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    converted = await exhibitor(admin, last_year)
    lead = (
        await create(admin, last_year, email="lead-002@example.test", phone="0812 1111 2222")
    ).json()

    r = await copy(admin, last_year, this_year, [converted["lead"]["id"], lead["id"]])
    assert r.status_code == 200, r.text
    assert r.json() == {"copied": 2, "skipped": []}

    async with get_sessionmaker()() as session:
        copies = (
            await session.scalars(
                select(ExhibitorLead)
                .where(ExhibitorLead.edition_id == this_year.id)
                .order_by(ExhibitorLead.email_normalized)
            )
        ).all()
    assert [c.email_normalized for c in copies] == [
        "booth-001@example.test",
        "lead-002@example.test",
    ]
    for c in copies:
        assert (c.stage, c.booth_id, c.booth_price, c.converted_at) == ("LEAD", None, None, None)
        assert c.exhibitor_account_id is None
    assert copies[1].phone_normalized is not None

    # Copying again skips what is already there.
    again = (await copy(admin, last_year, this_year, [lead["id"]])).json()
    assert again["copied"] == 0
    assert again["skipped"][0]["email"] == "lead-002@example.test"


async def test_copy_checks_both_editions() -> None:
    source, target = await make_edition(), await make_edition()
    admin = await admin_for(target)  # nothing in the source edition
    _, super_admin = await actor(RoleGrant("SUPER_ADMIN"))
    lead = (await create(super_admin, source)).json()

    assert (await copy(admin, source, target, [lead["id"]])).status_code == 404
    assert (await copy(super_admin, target, target, [lead["id"]])).status_code == 422
    unknown = await copy(super_admin, source, target, [str(uuid.uuid4())])
    assert unknown.status_code == 404


async def test_past_edition_order_forms_are_hidden_from_the_portal() -> None:
    last_year = await make_edition(exhibition_code="OLD", year=2027)
    this_year = await make_edition(exhibition_code="OLD", year=2028)
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    first = await exhibitor(admin, last_year)
    portal, _ = await accept(token_of(first["invitation"]))
    old_id = first["lead"]["id"]
    forms = f"{PORTAL}/exhibitors/{old_id}/order-forms"
    assert (await portal.get(forms)).status_code == 200

    second = await exhibitor(admin, this_year)
    assert second["invitation"]["purpose"] == "PASSWORD_RESET"
    me = (await portal.get(f"{PORTAL}/auth/me")).json()
    hidden = {e["edition_id"]: e["order_forms_hidden"] for e in me["exhibitors"]}
    assert hidden == {str(last_year.id): True, str(this_year.id): False}
    r = await portal.get(forms)
    assert (r.status_code, r.json()["error"]["code"]) == (404, "ORDER_FORMS_HIDDEN")
    new_forms = f"{PORTAL}/exhibitors/{second['lead']['id']}/order-forms"
    assert (await portal.get(new_forms)).status_code == 200

    # Staff still see the old edition's orders.
    staff = await admin.get("/api/v1/exhibitor-orders", params={"edition_id": str(last_year.id)})
    assert staff.status_code == 200
