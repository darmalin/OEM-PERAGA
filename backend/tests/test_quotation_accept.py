"""Accepting a quotation and the contract it makes (Phase 4 of docs/EXHIBITOR_QUOTATIONS.md)."""

from typing import Any

from httpx import AsyncClient

from app.core.storage import MemoryStorage
from tests.test_booths import LEADS, add_booth, move
from tests.test_exhibitor_contracts import FIELDS, contract_url, fill, upload
from tests.test_quotations import quote, setup

QUOTATIONS = "/api/v1/quotations"


async def accept(client: AsyncClient, q: dict[str, Any]) -> Any:
    current = (await client.get(f"{QUOTATIONS}/{q['id']}")).json()
    return await client.post(f"{QUOTATIONS}/{q['id']}/accept", json={"version": current["version"]})


async def lead_now(client: AsyncClient, lead: dict[str, Any]) -> dict[str, Any]:
    return dict((await client.get(f"{LEADS}/{lead['id']}")).json())


async def test_accept_at_lead_stage_then_convert(storage: MemoryStorage) -> None:
    edition, admin, lead = await setup()
    b12 = (await add_booth(admin, edition, "B12", area_sqm="126", price="611100000")).json()
    # 6 x 21 m raw space, 20% discount, VAT: IDR 542,656,800 like the Yesun sheet.
    q = (
        await quote(
            admin, lead, booth_id=b12["id"], width_m="6", length_m="21", complimentary_sqm="0",
            discounts=[{"label": "Special Discount", "percent": "20"}], stand_rate="4850000",
        )
    ).json()  # fmt: skip
    assert q["total_amount"] == "542656800.00"
    r = await accept(admin, q)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["accepted_at"] is not None) == ("ACCEPTED", True)
    # Still a Lead: no booth yet. Holding the quoted booth later takes the quoted price.
    assert (await lead_now(admin, lead))["booth_id"] is None
    lead = (await move(admin, await lead_now(admin, lead), "OPPORTUNITY")).json()
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": b12["id"], "version": lead["version"]}
    )
    assert r.json()["booth_price"] == "611100000.00"  # gross, before discount and VAT

    lead = await lead_now(admin, lead)
    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    c = (await admin.get(contract_url(lead["id"], portal=False))).json()
    assert (c["booth_price"], c["discount_amount"], c["vat_amount"], c["total_amount"]) == (
        "611100000.00",
        "122220000.00",
        "53776800.00",
        "542656800.00",
    )
    assert c["quotation_number"] == q["number"]
    form = c["form"]
    assert (form["stand_type"], form["width_m"], form["length_m"], form["area_sqm"]) == (
        "RAW_TWO_SIDE",
        "6.00",
        "21.00",
        "126.00",
    )
    assert [(d["label"], d["percent"]) for d in form["discounts"]] == [("Special Discount", "20")]
    r = await admin.get(f"{contract_url(lead['id'], portal=False)}/form")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    assert [t["amount"] for t in c["payment_terms"]] == [
        "162797040.00",
        "271328400.00",
        "108531360.00",
    ]
    # A discount edit recomputes the VAT on the same tax base.
    c = await fill(admin, contract_url(lead["id"], portal=False), discount_amount="111100000")
    assert (c["vat_amount"], c["total_amount"]) == ("55000000.00", "555000000.00")
    # Payments are counted against the total with VAT.
    pays = (await admin.get(f"{LEADS}/{lead['id']}/payments")).json()
    assert pays["outstanding_amount"] == "555000000.00"


async def test_accept_updates_holder_and_draft_contract(storage: MemoryStorage) -> None:
    edition, admin, lead = await setup()
    lead = (await move(admin, lead, "OPPORTUNITY")).json()
    a01 = (await add_booth(admin, edition, "A01", area_sqm="18")).json()
    lead = (
        await admin.put(
            f"{LEADS}/{lead['id']}/booth", json={"booth_id": a01["id"], "version": lead["version"]}
        )
    ).json()
    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    url = contract_url(lead["id"], portal=False)
    assert (await admin.get(url)).json()["vat_amount"] == "0.00"  # before any quotation

    first = (
        await quote(
            admin, lead, booth_id=a01["id"], width_m=None, length_m=None, complimentary_sqm="0"
        )
    ).json()
    second = (
        await quote(admin, lead, booth_id=a01["id"], width_m=None, length_m=None, complimentary_sqm="0", discounts=[{"label": "Special Discount", "percent": "10"}])
    ).json()  # fmt: skip
    assert (await accept(admin, first)).status_code == 200
    c = (await admin.get(url)).json()
    assert (c["quotation_number"], c["total_amount"]) == (first["number"], first["total_amount"])
    assert (await lead_now(admin, lead))["booth_price"] == first["gross_amount"]

    # Accepting another one replaces it: the first is superseded, the Draft follows.
    assert (await accept(admin, second)).status_code == 200
    assert (await admin.get(f"{QUOTATIONS}/{first['id']}")).json()["status"] == "SUPERSEDED"
    c = (await admin.get(url)).json()
    assert (c["quotation_number"], c["total_amount"]) == (second["number"], second["total_amount"])
    assert (await accept(admin, first)).json()["error"]["code"] == "QUOTATION_NOT_ISSUED"

    # Signed: no quotation changes the contract any more.
    c = await fill(admin, url, **FIELDS)
    assert (await upload(admin, url, c["version"])).status_code == 200
    third = (
        await quote(
            admin, lead, booth_id=a01["id"], width_m=None, length_m=None, complimentary_sqm="0"
        )
    ).json()
    assert (await accept(admin, third)).json()["error"]["code"] == "CONTRACT_SIGNED"
    assert (await admin.get(f"{QUOTATIONS}/{third['id']}")).json()["status"] == "ISSUED"


async def test_contract_keeps_a_rounded_total_and_typed_vat(storage: MemoryStorage) -> None:
    """Owner request 2026-12-06: the contract shows the quotation's own VAT and total."""
    edition, admin, lead = await setup()
    b12 = (await add_booth(admin, edition, "B12", area_sqm="126", price="611100000")).json()
    q = (
        await quote(
            admin, lead, booth_id=b12["id"], width_m="6", length_m="21", complimentary_sqm="0",
            stand_rate="4850000", discounts=[], vat_amount="50000000", rounded_total="600000000",
        )
    ).json()  # fmt: skip
    assert (q["cost_amount"], q["rounding_amount"]) == ("550000000.00", "-61100000.00")
    assert (await accept(admin, q)).status_code == 200
    lead = await lead_now(admin, lead)
    lead = (await move(admin, lead, "OPPORTUNITY")).json()
    await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": b12["id"], "version": lead["version"]}
    )
    lead = await lead_now(admin, lead)
    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    c = (await admin.get(contract_url(lead["id"], portal=False))).json()
    # The rounding (-61,100,000) comes off the price, so the contract adds up.
    assert (c["booth_price"], c["discount_amount"], c["vat_amount"], c["total_amount"]) == (
        "550000000.00",
        "0.00",
        "50000000.00",
        "600000000.00",
    )


async def test_contract_takes_the_pph(storage: MemoryStorage) -> None:
    """Owner request 2026-12-09: the contract's total is after the PPh the exhibitor withholds,
    and a staff discount change keeps it."""
    edition, admin, lead = await setup(pph_rate="10")
    b12 = (await add_booth(admin, edition, "B12", area_sqm="18", price="90900000")).json()
    q = (
        await quote(
            admin, lead, booth_id=b12["id"], width_m="3", length_m="6", complimentary_sqm="0",
            discounts=[{"label": "Early Bird Discount", "percent": "15"}],
        )
    ).json()  # fmt: skip
    assert q["total_amount"] == "78037650.00"
    assert (await accept(admin, q)).status_code == 200
    lead = (await move(admin, await lead_now(admin, lead), "OPPORTUNITY")).json()
    await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": b12["id"], "version": lead["version"]}
    )
    lead = await lead_now(admin, lead)
    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    url = contract_url(lead["id"], portal=False)
    c = (await admin.get(url)).json()
    assert (c["vat_amount"], c["pph_rate"], c["pph_amount"], c["total_amount"]) == (
        "8499150.00", "10.00", "7726500.00", "78037650.00",
    )  # fmt: skip

    r = await admin.patch(url, json={"discount_amount": "0", "version": c["version"]})
    assert r.status_code == 200, r.text
    c = r.json()
    # 90,900,000 + 9,999,000 VAT - 9,090,000 PPh
    assert (c["pph_amount"], c["total_amount"]) == ("9090000.00", "91809000.00")


async def test_idr_quotation_on_a_usd_booth(storage: MemoryStorage) -> None:
    """An accepted IDR quotation on a USD booth: the lead's price and its contract stay in IDR,
    whether the booth is held before or after the acceptance, and through Change Booth."""
    edition, admin, lead = await setup(pph_rate="10")
    c11 = await add_booth(admin, edition, "C11", area_sqm="18", price="1000000", currency="USD")
    c11 = c11.json()
    assert c11["currency"] == "USD"
    c12 = await add_booth(admin, edition, "C12", area_sqm="18", price="2000", currency="USD")
    c12 = c12.json()
    q = (
        await quote(
            admin, lead, booth_id=c11["id"], width_m="3", length_m="6", complimentary_sqm="0",
            discounts=[{"label": "Early Bird Discount", "percent": "15"}],
        )
    ).json()  # fmt: skip
    assert q["currency"] == "IDR"
    lead = (await move(admin, lead, "OPPORTUNITY")).json()
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": c11["id"], "version": lead["version"]}
    )
    lead = r.json()
    assert (lead["booth_price"], lead["booth_price_currency"]) == ("1000000.00", "USD")

    # Accepted while the lead holds the booth: the agreed price is the quotation's, in IDR.
    assert (await accept(admin, q)).status_code == 200
    lead = await lead_now(admin, lead)
    assert (lead["booth_price"], lead["booth_price_currency"]) == (q["gross_amount"], "IDR")
    assert (lead["booth_list_price"], lead["booth_currency"]) == ("1000000.00", "USD")

    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    url = contract_url(lead["id"], portal=False)
    c = (await admin.get(url)).json()
    assert (c["currency"], c["total_amount"]) == ("IDR", q["total_amount"])

    # Change Booth or Price on the same booth: a typed price is in the agreed IDR.
    lead = await lead_now(admin, lead)
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth",
        json={"booth_id": c11["id"], "price": "80000000", "version": lead["version"]},
    )
    assert r.status_code == 200, r.text
    assert (r.json()["booth_price"], r.json()["booth_price_currency"]) == ("80000000.00", "IDR")
    c = (await admin.get(url)).json()
    assert (c["booth_price"], c["currency"]) == ("80000000.00", "IDR")

    # Another booth, not quoted: its list price, in its own currency.
    lead = await lead_now(admin, lead)
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": c12["id"], "version": lead["version"]}
    )
    assert r.status_code == 200, r.text
    assert (r.json()["booth_price"], r.json()["booth_price_currency"]) == ("2000.00", "USD")
    c = (await admin.get(url)).json()
    assert (c["booth_price"], c["currency"]) == ("2000.00", "USD")

    # A price typed in for another booth is in that booth's currency, as the form shows it.
    lead = await lead_now(admin, lead)
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth",
        json={"booth_id": c11["id"], "price": "1500", "version": lead["version"]},
    )
    assert (r.json()["booth_price"], r.json()["booth_price_currency"]) == ("1500.00", "USD")
    lead = await lead_now(admin, lead)
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": c12["id"], "version": lead["version"]}
    )
    assert r.status_code == 200, r.text

    # Back to the quoted booth: the quotation's price and currency again.
    lead = await lead_now(admin, lead)
    r = await admin.put(
        f"{LEADS}/{lead['id']}/booth", json={"booth_id": c11["id"], "version": lead["version"]}
    )
    assert (r.json()["booth_price"], r.json()["booth_price_currency"]) == (q["gross_amount"], "IDR")
    c = (await admin.get(url)).json()
    assert (c["booth_price"], c["currency"]) == (q["gross_amount"], "IDR")


async def test_idr_quotation_accepted_before_the_usd_booth_is_held(
    storage: MemoryStorage,
) -> None:
    edition, admin, lead = await setup()
    c11 = await add_booth(admin, edition, "C11", area_sqm="18", price="1000000", currency="USD")
    c11 = c11.json()
    q = (
        await quote(
            admin, lead, booth_id=c11["id"], width_m="3", length_m="6", complimentary_sqm="0"
        )
    ).json()
    assert (await accept(admin, q)).status_code == 200
    lead = (await move(admin, await lead_now(admin, lead), "OPPORTUNITY")).json()
    lead = (
        await admin.put(
            f"{LEADS}/{lead['id']}/booth", json={"booth_id": c11["id"], "version": lead["version"]}
        )
    ).json()
    assert (lead["booth_price"], lead["booth_price_currency"]) == (q["gross_amount"], "IDR")
    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    c = (await admin.get(contract_url(lead["id"], portal=False))).json()
    assert (c["booth_price"], c["currency"]) == (q["gross_amount"], "IDR")
