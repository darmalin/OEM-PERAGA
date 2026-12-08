"""Several PICs per exhibitor lead, and the list of every PIC (owner request 2026-12-07)."""

from typing import Any

from app.modules.exhibitions.models import Edition
from tests.factories import RoleGrant, actor, make_edition
from tests.test_exhibitor_copy import copy
from tests.test_exhibitor_leads import SALES_ROLE, URL, admin_for, create, sales_role

CONTACTS = "/api/v1/exhibitor-contacts"


def pics(edition: Edition, **params: Any) -> dict[str, Any]:
    return {"edition_id": str(edition.id), **params}


async def test_pics_of_a_lead_and_the_main_one() -> None:
    edition = await make_edition()
    admin = await admin_for(edition)
    lead = (await create(admin, edition, salutation="Ms.", job_title="Owner")).json()
    url = f"{URL}/{lead['id']}/contacts"

    r = await admin.post(
        url, json={"salutation": "Mr.", "name": "Budi", "email": "budi@example.test"}
    )
    assert r.status_code == 201, r.text
    budi = r.json()
    r = await admin.post(url, json={"name": "No Email", "phone": "0812-1111-2222"})
    assert r.status_code == 201, r.text
    no_email = r.json()
    assert (await admin.post(url, json={"name": "X", "email": "nope"})).status_code == 422

    listed = (await admin.get(url)).json()
    assert [(c["name"], c["is_primary"]) for c in listed] == [
        ("Test Contact", True), ("Budi", False), ("No Email", False),
    ]  # fmt: skip
    assert listed[0]["salutation"] == "Ms."

    r = await admin.put(
        f"{CONTACTS}/{budi['id']}",
        json={"name": "Budi Santoso", "email": "budi@example.test", "version": budi["version"]},
    )
    assert r.status_code == 200, r.text
    budi = r.json()

    # Budi becomes the main PIC: the lead takes his details, the old main one becomes a PIC.
    r = await admin.post(f"{CONTACTS}/{no_email['id']}/make-primary?version=1")
    assert r.status_code == 422  # the main PIC needs an email
    r = await admin.post(f"{CONTACTS}/{budi['id']}/make-primary?version={budi['version']}")
    assert r.status_code == 200, r.text
    assert [(c["name"], c["is_primary"]) for c in r.json()] == [
        ("Budi Santoso", True), ("Test Contact", False), ("No Email", False),
    ]  # fmt: skip
    now = (await admin.get(f"{URL}/{lead['id']}")).json()
    assert (now["contact_name"], now["email"], now["salutation"]) == (
        "Budi Santoso", "budi@example.test", None,
    )  # fmt: skip

    # An email another lead of the edition uses cannot become the main one.
    other = (await create(admin, edition, email="taken@example.test")).json()
    taken = (await admin.post(url, json={"name": "T", "email": "taken@example.test"})).json()
    r = await admin.post(f"{CONTACTS}/{taken['id']}/make-primary?version={taken['version']}")
    assert r.status_code == 409
    assert other["id"]

    r = await admin.delete(f"{CONTACTS}/{taken['id']}?version={taken['version']}")
    assert r.status_code == 204
    assert len((await admin.get(url)).json()) == 3


async def test_every_pic_of_an_edition_in_scope() -> None:
    edition = await make_edition()
    await sales_role()
    admin = await admin_for(edition)
    _, sales = await actor(RoleGrant(SALES_ROLE, "OWNED", edition.id))
    theirs = (await create(admin, edition, company_name="Admin Corp")).json()
    await admin.post(f"{URL}/{theirs['id']}/contacts", json={"name": "Second PIC"})
    mine = (await create(sales, edition, email="mine@example.test", company_name="Mine")).json()
    await sales.post(f"{URL}/{mine['id']}/contacts", json={"name": "My Second"})

    page = (await admin.get(CONTACTS, params=pics(edition))).json()
    assert page["total"] == 4
    assert [(i["company_name"], i["name"]) for i in page["items"]] == [
        ("Admin Corp", "Test Contact"), ("Admin Corp", "Second PIC"),
        ("Mine", "Test Contact"), ("Mine", "My Second"),
    ]  # fmt: skip
    found = (await admin.get(CONTACTS, params=pics(edition, q="second"))).json()
    assert [i["name"] for i in found["items"]] == ["Second PIC", "My Second"]

    # A sales person sees the PICs of their own leads only.
    own = (await sales.get(CONTACTS, params=pics(edition))).json()
    assert {i["company_name"] for i in own["items"]} == {"Mine"}
    assert (await sales.get(f"{URL}/{theirs['id']}/contacts")).status_code == 404


async def test_copy_leads_carries_the_pics() -> None:
    source, target = await make_edition(), await make_edition()
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    lead = (await create(admin, source)).json()
    await admin.post(f"{URL}/{lead['id']}/contacts", json={"name": "Finance", "job_title": "CFO"})
    assert (await copy(admin, source, target, None)).status_code == 200
    page = (await admin.get(CONTACTS, params=pics(target))).json()
    assert [(i["name"], i["job_title"]) for i in page["items"]] == [
        ("Test Contact", None), ("Finance", "CFO"),
    ]  # fmt: skip
