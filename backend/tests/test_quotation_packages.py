"""Package quotations and VAT-included prices (owner request 2026-12-13).

The official Application and Contract Forms of INA2027 BAZAR and BYB sell whole booths (2x2, 4x2,
and a 2x3 booth) rather than per sqm, and their USD forms print "Booth price includes VAT".
"""

from decimal import Decimal

from app.core.storage import MemoryStorage
from app.modules.quotations.rules import Discount, Term, compute
from tests.test_booths import LEADS, add_booth, move
from tests.test_exhibitor_contracts import contract_url
from tests.test_quotations import setup

BAZAR = {
    "packages": [
        {
            "code": "B2X2",
            "label": "2x2 Shell Scheme",
            "stand_type": "SHELL_ONE_SIDE",
            "width_m": "2",
            "length_m": "2",
            "currency": "IDR",
            "price": "7500000",
        },
        {
            "code": "B4X2",
            "label": "4x2 Shell Scheme",
            "stand_type": "SHELL_ONE_SIDE",
            "width_m": "4",
            "length_m": "2",
            "currency": "IDR",
            "price": "14500000",
        },
    ],
    "vat_included_currencies": ["USD"],
    "rate_notes": "DOUBLE DECK: an additional 50% of the raw space price.",
}


def test_package_calculation() -> None:
    a = compute(
        width_m=None, length_m=None, area_sqm=Decimal(16), complimentary_sqm=Decimal(0),
        stand_rate=Decimal(14500000), raw_rate=Decimal(0),
        discounts=[Discount("Special Discount", Decimal(10))],
        vat_rate=Decimal(12), vat_base_num=11, vat_base_den=12,
        terms=[Term("All", Decimal(100), None)],
        package_price=Decimal(14500000), package_qty=2,
    )  # fmt: skip
    assert (a.area_sqm, a.gross_amount, a.discount_amount) == (
        Decimal("16.00"),
        Decimal("29000000.00"),
        Decimal("2900000.00"),
    )
    assert (a.cost_amount, a.vat_amount, a.total_amount) == (
        Decimal("26100000.00"),
        Decimal("2871000.00"),
        Decimal("28971000.00"),
    )


async def test_package_quotation_and_its_contract_form(storage: MemoryStorage) -> None:
    edition, admin, lead = await setup(**BAZAR)
    r = await admin.get(f"/api/v1/editions/{edition.id}/quotation-settings")
    assert r.status_code == 200, r.text
    settings = r.json()
    assert [p["code"] for p in settings["packages"]] == ["B2X2", "B4X2"]
    assert settings["vat_included_currencies"] == ["USD"]
    assert settings["rate_notes"].startswith("DOUBLE DECK")

    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={
            "package_code": "B4X2",
            "package_qty": 2,
            "issued_on": "2026-07-17",
            "discounts": [{"label": "Special Discount", "percent": "10"}],
        },
    )
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["package_code"], q["package_label"], q["package_qty"]) == (
        "B4X2",
        "4x2 Shell Scheme",
        2,
    )
    assert (q["stand_type"], q["area_sqm"], q["charged_sqm"]) == (
        "SHELL_ONE_SIDE",
        "16.00",
        "16.00",
    )
    assert (q["gross_amount"], q["discount_amount"], q["total_amount"]) == (
        "29000000.00",
        "2900000.00",
        "28971000.00",
    )

    # A preview needs no package size: the package supplies it.
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations/preview",
        json={"package_code": "B2X2", "package_qty": 1, "issued_on": "2026-07-17"},
    )
    assert r.status_code == 200, r.text
    assert (r.json()["area_sqm"], r.json()["gross_amount"]) == ("4.00", "7500000.00")

    # Accept, hold a booth, convert: the contract form prints the package and the rate table.
    assert (
        await admin.post(f"/api/v1/quotations/{q['id']}/accept", json={"version": q["version"]})
    ).status_code == 200
    booth = (await add_booth(admin, edition, "B01", area_sqm="16")).json()
    lead = (await move(admin, lead, "OPPORTUNITY")).json()
    lead = (
        await admin.put(
            f"{LEADS}/{lead['id']}/booth",
            json={"booth_id": booth["id"], "version": lead["version"]},
        )
    ).json()
    r = await admin.post(f"{LEADS}/{lead['id']}/convert", json={"version": lead["version"]})
    assert r.status_code == 200, r.text
    r = await admin.get(f"{contract_url(lead['id'], portal=False)}/form")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")


async def test_vat_included_price(storage: MemoryStorage) -> None:
    _edition, admin, lead = await setup(**BAZAR)
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={
            "stand_type": "RAW_ONE_SIDE",
            "currency": "USD",
            "width_m": "6",
            "length_m": "21",
            "issued_on": "2026-07-17",
        },
    )
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["vat_included"], q["vat_rate"], q["vat_amount"]) == (True, "0.00", "0.00")
    assert q["total_amount"] == "45990.00"  # 126 sqm x USD 365


async def test_package_needs_one_of_the_settings(storage: MemoryStorage) -> None:
    _edition, admin, lead = await setup()  # SETTINGS has no packages
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations", json={"package_code": "B4X2", "package_qty": 1}
    )
    assert r.status_code == 422
    assert "package_code" in r.json()["error"]["fields"]
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations", json={"package_qty": 1}
    )  # no stand and no package
    assert r.status_code == 422


async def test_package_price_booth_and_code(storage: MemoryStorage) -> None:
    edition, admin, lead = await setup(**BAZAR)
    booth = (await add_booth(admin, edition, "BZ1", area_sqm="8")).json()
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={
            "package_code": "b2x2",  # the settings keep it upper case
            "package_qty": 2,
            "stand_rate": "7000000",  # a price for this company, as a per-sqm rate can be
            "booth_id": booth["id"],
            "issued_on": "2026-07-17",
        },
    )
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["package_code"], q["stand_rate"], q["gross_amount"]) == (
        "B2X2",
        "7000000.00",
        "14000000.00",
    )
    assert (q["booth_id"], q["booth_code"]) == (booth["id"], "BZ1")
    pdf = await admin.get(f"/api/v1/quotations/{q['id']}/pdf")
    assert pdf.status_code == 200, pdf.text


async def test_package_has_no_complimentary_space(storage: MemoryStorage) -> None:
    _edition, admin, lead = await setup(**BAZAR)
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={"package_code": "B4X2", "package_qty": 2, "complimentary_sqm": "2"},
    )
    assert r.status_code == 422
    assert "complimentary_sqm" in r.json()["error"]["fields"]


async def test_vat_is_not_added_on_a_vat_included_price(storage: MemoryStorage) -> None:
    _edition, admin, lead = await setup(**BAZAR | {"vat_included_currencies": ["IDR"]})
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={"package_code": "B2X2", "pph": False, "issued_on": "2026-07-17"},
    )
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["vat_included"], q["vat_amount"], q["total_amount"]) == (
        True,
        "0.00",
        "7500000.00",
    )
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations", json={"package_code": "B2X2", "vat": True}
    )
    assert r.status_code == 422
    assert "vat" in r.json()["error"]["fields"]
