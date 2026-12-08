"""The Application and Contract Form: filled in the portal, printed as a PDF (owner request
2026-12-07)."""

from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.db import get_sessionmaker
from app.core.storage import MemoryStorage
from tests.factories import make_edition
from tests.test_exhibitor_contracts import contract_url, portal_exhibitor
from tests.test_exhibitor_leads import admin_for
from tests.test_exhibitor_portal import LEADS

FORM = {
    "pic_salutation": "Ms.",
    "pic_name": "Novy Andriani",
    "pic_job_title": "Marketing Manager",
    "pic_phone": "+62 812 1111 2222",
    "company_address": "Jl. Gatot Subroto 5",
    "city": "Bandung",
    "post_code": "40123",
    "country": "ID",
    "notification_email": "admin@maju.example",
    "website": "maju.example",
    "intended_exhibits": "Yarn, fabric",
}


async def test_exhibitor_fills_the_form(storage: MemoryStorage) -> None:
    edition = await make_edition()
    admin = await admin_for(edition)
    portal, lead_id = await portal_exhibitor(admin, edition)
    url = contract_url(lead_id)

    contract = (await portal.get(url)).json()
    lead = (await admin.get(f"{LEADS}/{lead_id}")).json()
    # Filled in from the lead when the contract was made.
    assert (contract["pic_name"], contract["form"]["email"]) == (
        lead["contact_name"],
        lead["email"],
    )

    r = await portal.patch(url, json=FORM | {"version": contract["version"]})
    assert r.status_code == 200, r.text
    contract = r.json()
    assert (
        contract["pic_salutation"],
        contract["pic_job_title"],
        contract["pic_phone"],
        contract["company_address"],
    ) == ("Ms.", "Marketing Manager", "+62 812 1111 2222", "Jl. Gatot Subroto 5")
    form = contract["form"]
    assert (form["country"], form["notification_email"], form["intended_exhibits"]) == (
        "ID",
        "admin@maju.example",
        "Yarn, fabric",
    )
    assert form["website"].endswith("maju.example")
    # The company details are the lead's.
    lead = (await admin.get(f"{LEADS}/{lead_id}")).json()
    assert (lead["address"], lead["city"], lead["post_code"], lead["country"]) == (
        "Jl. Gatot Subroto 5",
        "Bandung",
        "40123",
        "ID",
    )
    async with get_sessionmaker()() as session:
        entry = await session.scalar(select(AuditLog).where(AuditLog.action == "contract_form"))
    assert entry is not None and entry.source == "PORTAL"

    r = await portal.patch(
        url, json={"notification_email": "not an email", "version": contract["version"]}
    )
    assert r.status_code == 422
    assert "notification_email" in r.json()["error"]["fields"]
    r = await portal.patch(url, json={"email": "new@maju.example", "version": contract["version"]})
    assert r.status_code == 422  # the login email is not the exhibitor's to change here

    for client, form_url in ((portal, url), (admin, contract_url(lead_id, portal=False))):
        r = await client.get(f"{form_url}/form")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/pdf"
        assert r.content.startswith(b"%PDF")
        assert f"Application and Contract Form {edition.code}-C-0001.pdf" in (
            r.headers["content-disposition"]
        )


async def test_form_is_the_exhibitors_own(storage: MemoryStorage) -> None:
    edition = await make_edition()
    admin = await admin_for(edition)
    portal, _ = await portal_exhibitor(admin, edition)
    _, other_id = await portal_exhibitor(admin, edition, "booth-002@example.test", "A02")
    r = await portal.get(f"{contract_url(other_id)}/form")
    assert r.status_code == 404
