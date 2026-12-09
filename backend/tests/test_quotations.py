"""Quotations before a lead becomes an exhibitor (Phase 2 of docs/EXHIBITOR_QUOTATIONS.md).
The amounts are those of the sales team's Excel sheets."""

import base64
from decimal import Decimal
from typing import Any

from httpx import AsyncClient

from app.core.storage import MemoryStorage
from app.modules.exhibitions.models import Edition
from app.modules.quotations.rules import Discount, Term, compute
from tests.factories import RoleGrant, actor, make_edition
from tests.test_booths import LEADS, add_booth, opportunity
from tests.test_exhibitor_leads import SALES_ROLE, admin_for, create, move, sales_role

SETTINGS = {
    "code": "IIT",
    "start_number": 113,
    "letter_name": "INATEX 2027 (The 23rd Indonesia International Textile Sourcing Expo)",
    "event_text": "14-17 April 2027 at JIEXPO Kemayoran",
    "rates": [
        *(
            {"currency": cur, "stand_type": f"{kind}_{side}", "rate": rate}
            for cur, kind, rate in (
                ("IDR", "RAW", "5050000"),
                ("IDR", "SHELL", "5100000"),
                ("USD", "RAW", "365"),
                ("USD", "SHELL", "395"),
            )
            for side in ("ONE_SIDE", "TWO_SIDE", "THREE_SIDE", "ISLAND")
        ),
    ],
    "terms": [
        {"label": "Booking Fee", "percent": "30", "due_on": "2026-07-24"},
        {"label": "First Payment", "percent": "50", "due_on": "2026-11-01"},
        {"label": "Last Payment", "percent": "20", "due_on": "2027-02-01"},
    ],
    # The Excel sheets these tests follow take no PPh; test_pph_comes_off_the_total does.
    "pph_rate": "0",
    "signer_name": "Sephy Yusianty",
    "signer_title": "Sales & Marketing",
}
# PT. ASIA PACIFIC RAYON, sheet INA IDR of the raw space file.
APR = {
    "stand_type": "RAW_TWO_SIDE",
    "width_m": "15.5",
    "length_m": "18",
    "complimentary_sqm": "21",
    "discounts": [{"label": "Special Discount", "percent": "25"}],
    "issued_on": "2026-07-17",
    "attention": "Ms. Novy",
    "recipient_address": "Jl. Teluk Betung No. 31 Kebon Melati, Tanah Abang\nJakarta Pusat 10230",
}


SIGNER = "/api/v1/quotation-signer"


def url(edition: Edition) -> str:
    return f"/api/v1/editions/{edition.id}/quotation-settings"


async def sign(client: AsyncClient, name: str = "Sephy Yusianty") -> None:
    """The sales person's own signature, needed before making a quotation."""
    r = await client.put(SIGNER, json={"name": name, "title": "Sales & Marketing"})
    assert r.status_code == 200, r.text
    r = await client.post(f"{SIGNER}/signature", files={"file": ("s.png", PNG, "image/png")})
    assert r.status_code == 200, r.text


async def setup(**settings: Any) -> tuple[Edition, AsyncClient, dict[str, Any]]:
    edition = await make_edition()
    admin = await admin_for(edition)
    r = await admin.put(url(edition), json=SETTINGS | settings)
    assert r.status_code == 200, r.text
    await sign(admin)
    lead = (await create(admin, edition, email="apr@example.test")).json()
    return edition, admin, lead


async def quote(client: AsyncClient, lead: dict[str, Any], **body: Any) -> Any:
    return await client.post(f"{LEADS}/{lead['id']}/quotations", json=APR | body)


def test_calculation_matches_the_excel_sheets() -> None:
    terms = [
        Term("A", Decimal(30), None),
        Term("B", Decimal(50), None),
        Term("C", Decimal(20), None),
    ]
    # PT. YESUN, sheet IIT IDR: 6 x 21 m, 20% special discount.
    a = compute(
        width_m=Decimal(6), length_m=Decimal(21), area_sqm=None, complimentary_sqm=Decimal(0),
        stand_rate=Decimal(4850000), raw_rate=Decimal(4850000), discounts=[Discount("Special Discount", Decimal(20))],
        vat_rate=Decimal(12), vat_base_num=11, vat_base_den=12, terms=terms,
    )  # fmt: skip
    assert (a.charged_sqm, a.discount_amount, a.cost_amount, a.total_amount) == (
        Decimal(126),
        Decimal("122220000.00"),
        Decimal("488880000.00"),
        Decimal("542656800.00"),
    )
    assert a.term_amounts == (
        Decimal("162797040.00"),
        Decimal("271328400.00"),
        Decimal("108531360.00"),
    )


async def test_settings() -> None:
    edition = await make_edition()
    admin = await admin_for(edition)
    r = await admin.get(url(edition))
    assert r.status_code == 200, r.text
    assert (r.json()["exists"], r.json()["code"], len(r.json()["terms"])) == (False, None, 3)

    bad = SETTINGS | {"terms": [{"label": "All", "percent": "90"}]}
    assert (await admin.put(url(edition), json=bad)).status_code == 422
    twice = SETTINGS | {"rates": SETTINGS["rates"] + [SETTINGS["rates"][0]]}
    assert (await admin.put(url(edition), json=twice)).status_code == 422
    r = await admin.put(url(edition), json=SETTINGS)
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["exists"], out["code"], out["next_number"], out["version"]) == (True, "IIT", 113, 1)
    r = await admin.put(url(edition), json=SETTINGS | {"place": "Surabaya", "version": 1})
    assert r.json()["place"] == "Surabaya"
    assert (await admin.put(url(edition), json=SETTINGS | {"version": 1})).status_code == 409

    # Sales read the settings (the form starts from them) but do not change them.
    await sales_role()
    _, sales = await actor(RoleGrant(SALES_ROLE, "EDITION", edition.id))
    assert (await sales.get(url(edition))).status_code == 200
    assert (await sales.put(url(edition), json=SETTINGS | {"version": 2})).status_code == 403


async def test_raw_space_quotation_like_the_excel() -> None:
    _edition, admin, lead = await setup()
    r = await admin.post(f"{LEADS}/{lead['id']}/quotations/preview", json=APR)
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["number"] == "113/PNJS/IIT/VII/2026"
    assert (preview["area_sqm"], preview["charged_sqm"]) == ("279.00", "258.00")
    assert (preview["discount_amount"], preview["cost_amount"]) == ("325725000.00", "977175000.00")
    assert (preview["vat_amount"], preview["total_amount"]) == ("107489250.00", "1084664250.00")
    assert [t["amount"] for t in preview["terms"]] == [
        "325399275.00",
        "542332125.00",
        "216932850.00",
    ]
    assert preview["attention"] == "Ms. Novy"
    assert preview["recipient_company"] == "Example Corp"  # the lead's company by default

    # A preview takes no number; Create takes the one shown.
    again = (await admin.post(f"{LEADS}/{lead['id']}/quotations/preview", json=APR)).json()
    assert again["number"] == preview["number"]
    r = await quote(admin, lead)
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["number"], q["status"], q["total_amount"]) == (
        "113/PNJS/IIT/VII/2026",
        "ISSUED",
        "1084664250.00",
    )
    assert (await quote(admin, lead)).json()["number"] == "114/PNJS/IIT/VII/2026"


async def test_shell_scheme_in_usd() -> None:
    _edition, admin, lead = await setup()
    r = await quote(
        admin, lead, stand_type="SHELL_TWO_SIDE", currency="USD", width_m="3", length_m="3",
        complimentary_sqm="0", discounts=[{"label": "Special Discount", "percent": "15"}],
    )  # fmt: skip
    assert r.status_code == 201, r.text
    q = r.json()
    # 9 sqm x USD 395, minus 15% of the raw space cost (9 x 365); no VAT in USD.
    assert (q["gross_amount"], q["discount_amount"], q["vat_amount"], q["total_amount"]) == (
        "3555.00",
        "492.75",
        "0.00",
        "3062.25",
    )
    assert q["includes"].startswith("Wall panels, fascia")
    # VAT can be switched on.
    q = (await quote(admin, lead, currency="USD", vat=True, complimentary_sqm="0")).json()
    assert q["vat_amount"] != "0.00"


async def test_booth_terms_and_overrides() -> None:
    edition, admin, lead = await setup()
    lead = await opportunity(admin, edition, "booth-q@example.test")
    a01 = (await add_booth(admin, edition, "A01", area_sqm="18")).json()
    body = {"stand_type": "RAW_ONE_SIDE", "booth_id": a01["id"], "stand_rate": "4000000"}
    r = await admin.post(f"{LEADS}/{lead['id']}/quotations", json=body)
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["booth_code"], q["area_sqm"], q["total_amount"]) == ("A01", "18.00", "79920000.00")
    assert q["discounts"] == []

    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={
            "stand_type": "RAW_ONE_SIDE",
            "area_sqm": "18",
            "terms": [{"label": "Full", "percent": "60"}],
        },
    )
    assert r.status_code == 422
    r = await admin.post(
        f"{LEADS}/{lead['id']}/quotations",
        json={
            "stand_type": "RAW_ONE_SIDE",
            "booth_code": "Z9",
            "area_sqm": "18",
            "complimentary_sqm": "18",
        },
    )
    assert r.status_code == 422
    assert "complimentary_sqm" in r.json()["error"]["fields"]


async def test_revision_history_and_cancel() -> None:
    _edition, admin, lead = await setup()
    first = (await quote(admin, lead)).json()
    second = (
        await quote(
            admin,
            lead,
            discounts=[{"label": "Special Discount", "percent": "30"}],
            replaces_id=first["id"],
        )
    ).json()
    assert second["replaces_id"] == first["id"]
    history = (await admin.get(f"{LEADS}/{lead['id']}/quotations")).json()
    assert [(h["number"], h["status"]) for h in history] == [
        ("114/PNJS/IIT/VII/2026", "ISSUED"),
        ("113/PNJS/IIT/VII/2026", "SUPERSEDED"),
    ]
    assert history[1]["replaced_by_number"] == "114/PNJS/IIT/VII/2026"
    r = await quote(admin, lead, replaces_id=first["id"])
    assert r.json()["error"]["code"] == "QUOTATION_NOT_ISSUED"

    r = await admin.post(
        f"/api/v1/quotations/{second['id']}/cancel",
        json={"reason": "Company chose a smaller booth", "version": second["version"]},
    )
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["cancel_reason"]) == (
        "CANCELLED",
        "Company chose a smaller booth",
    )
    r = await admin.post(
        f"/api/v1/quotations/{second['id']}/cancel",
        json={"reason": "again", "version": r.json()["version"]},
    )
    assert r.status_code == 409


async def test_rules_and_access() -> None:
    edition = await make_edition()
    admin = await admin_for(edition)
    lead = (await create(admin, edition)).json()
    # Each sales person signs their own quotations (owner request 2026-12-07).
    r = await quote(admin, lead)
    assert r.json()["error"]["code"] == "SIGNATURE_REQUIRED"
    assert (await admin.get(SIGNER)).json()["ready"] is False
    await sign(admin)
    assert (await admin.get(SIGNER)).json()["ready"] is True
    r = await quote(admin, lead)
    assert r.json()["error"]["code"] == "QUOTATION_SETTINGS_MISSING"
    assert (await admin.put(url(edition), json=SETTINGS)).status_code == 200
    lost = await move(admin, lead, "LOST", lost_reason="No budget")
    assert lost.status_code == 200, lost.text
    assert (await quote(admin, lead)).json()["error"]["code"] == "LEAD_LOST"

    # Another edition with the same code continues the same numbers.
    other = await make_edition()
    other_admin = await admin_for(other)
    assert (await other_admin.put(url(other), json=SETTINGS)).status_code == 200
    await sign(other_admin, "Other Sales")
    other_lead = (await create(other_admin, other, email="other@example.test")).json()
    assert (await quote(other_admin, other_lead)).json()["number"] == "113/PNJS/IIT/VII/2026"
    fresh = (await create(admin, edition, email="fresh@example.test")).json()
    assert (await quote(admin, fresh)).json()["number"] == "114/PNJS/IIT/VII/2026"

    # Out of the caller's editions: not found.
    assert (await other_admin.get(f"{LEADS}/{lead['id']}/quotations")).status_code == 404


# 1 x 1 PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


async def test_signature_and_pdf(storage: MemoryStorage) -> None:
    edition, admin, lead = await setup()
    settings = (await admin.get(url(edition))).json()
    r = await admin.post(
        f"{url(edition)}/signature",
        data={"version": str(settings["version"])},
        files={"file": ("sign.gif", b"GIF89a", "image/gif")},
    )
    assert r.status_code == 422
    broken = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    r = await admin.post(
        f"{url(edition)}/signature",
        data={"version": str(settings["version"])},
        files={"file": ("sign.png", broken, "image/png")},
    )
    assert r.status_code == 422
    r = await admin.post(
        f"{url(edition)}/signature",
        data={"version": str(settings["version"])},
        files={"file": ("sign.png", PNG, "image/png")},
    )
    assert r.status_code == 200, r.text
    assert r.json()["has_signature"] is True
    assert (await admin.get(f"{url(edition)}/signature")).content == PNG

    q = (await quote(admin, lead)).json()
    r = await admin.get(f"/api/v1/quotations/{q['id']}/pdf")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF-")
    assert "Quotation 113-PNJS-IIT-VII-2026.pdf" in r.headers["content-disposition"]


def test_rounded_total_manual_vat_and_fixed_terms() -> None:
    """Owner request 2026-12-06: a rounded total moves the cost and the VAT; VAT and terms can
    be amounts."""
    base = {
        "width_m": None, "length_m": None, "area_sqm": Decimal(10), "complimentary_sqm": Decimal(0),
        "stand_rate": Decimal(1000000), "raw_rate": Decimal(1000000),
        "vat_rate": Decimal(12), "vat_base_num": 11, "vat_base_den": 12,
    }  # fmt: skip
    discounts = [
        Discount("Early Bird Discount", Decimal(10)),
        Discount("Loyalty", None, Decimal(50000)),
    ]
    terms = [
        Term("Deposit", None, None, Decimal(5000000)),
        Term("A", Decimal(50), None),
        Term("B", Decimal(50), None),
    ]
    a = compute(**base, discounts=discounts, terms=terms)
    # 10 sqm x 1,000,000 - (10% of raw space = 1,000,000) - 50,000 = 8,950,000 (+ 11% = 984,500)
    assert (a.discount_amounts, a.cost_amount, a.vat_amount) == (
        (Decimal("1000000.00"), Decimal("50000.00")),
        Decimal("8950000.00"),
        Decimal("984500.00"),
    )
    assert a.term_amounts == (Decimal("5000000.00"), Decimal("2467250.00"), Decimal("2467250.00"))
    # Each term's share of 9,934,500, as printed.
    assert a.term_percents == (Decimal("50.33"), Decimal("24.84"), Decimal("24.84"))

    r = compute(**base, discounts=discounts, rounded_total=Decimal(10000000), terms=terms)
    # The total is 10,000,000: VAT 11/111 of it, the cost the rest, the change as rounding.
    assert (r.vat_amount, r.cost_amount, r.total_amount) == (
        Decimal("990990.99"),
        Decimal("9009009.01"),
        Decimal("10000000.00"),
    )
    assert r.rounding_amount == Decimal("59009.01")

    m = compute(
        **base,
        discounts=[],
        vat_amount=Decimal(1000000),
        rounded_total=Decimal(12000000),
        terms=terms,
    )
    assert (m.vat_amount, m.cost_amount, m.rounding_amount) == (
        Decimal("1000000.00"),
        Decimal("11000000.00"),
        Decimal("1000000.00"),
    )


async def test_quotation_extras_in_the_api(storage: MemoryStorage) -> None:
    _edition, admin, lead = await setup()
    extras = {
        "discounts": [
            {"label": "Early Bird Discount", "percent": "10"},
            {"label": "Loyalty Discount", "amount": "1000000"},
        ],
        "vat_amount": "10000000",
        "rounded_total": "900000000",
        "title": "Hall A, front row",
        "sales_note": "Agreed by phone; do not print.",
        "terms": [
            {"label": "Deposit", "amount": "100000000"},
            {"label": "Balance", "percent": "100", "due_on": "2027-02-01"},
        ],
    }
    r = await quote(admin, lead, **extras)
    assert r.status_code == 201, r.text
    q = r.json()
    assert [(d["label"], d["amount"]) for d in q["discounts"]] == [
        ("Early Bird Discount", "130290000.00"), ("Loyalty Discount", "1000000.00"),
    ]  # fmt: skip
    assert (q["vat_manual"], q["vat_amount"], q["total_amount"]) == (
        True,
        "10000000.00",
        "900000000.00",
    )
    assert q["cost_amount"] == "890000000.00"
    assert [(t["amount"], t["percent"], t["fixed"], t["share"]) for t in q["terms"]] == [
        ("100000000.00", "11.11", True, None), ("800000000.00", "88.89", False, "100"),
    ]  # fmt: skip
    assert (q["title"], q["sales_note"]) == ("Hall A, front row", "Agreed by phone; do not print.")

    pdf = await admin.get(f"/api/v1/quotations/{q['id']}/pdf")
    assert pdf.status_code == 200, pdf.text
    assert b"do not print" not in pdf.content
    assert (
        'filename="Example Corp - Quotation 113-PNJS-IIT-VII-2026.pdf"'
        in pdf.headers["content-disposition"]
    )

    # Only fixed terms: they must add up to the total.
    bad = await quote(admin, lead, terms=[{"label": "All", "amount": "1"}])
    assert bad.status_code == 422
    assert "terms" in bad.json()["error"]["fields"]
    bad = await quote(admin, lead, discounts=[{"label": "Big", "amount": "999999999999"}])
    assert bad.status_code == 422
    assert "discounts" in bad.json()["error"]["fields"]
    bad = await quote(admin, lead, discounts=[{"label": "Both", "percent": "5", "amount": "5"}])
    assert bad.status_code == 422


async def test_stand_types_minimum_includes_and_dated_terms(storage: MemoryStorage) -> None:
    """Owner request 2026-12-07: eight stand types, the form's minimum sizes, what each kind
    includes, terms by date, and the creator's own signature on the letter."""
    schedules = [
        {
            "starts_on": "2026-11-01",
            "terms": [
                {"label": "Initial Payment", "percent": "80"},
                {"label": "Final Payment", "percent": "20", "due_on": "2027-02-01"},
            ],
        },
        {"starts_on": "2027-02-01", "terms": [{"label": "Full Payment", "percent": "100"}]},
    ]
    edition, admin, lead = await setup(term_schedules=schedules)
    settings = (await admin.get(url(edition))).json()
    assert (settings["raw_min_sqm"], settings["shell_min_sqm"]) == ("18.00", "9.00")
    assert settings["raw_includes"] is None  # not saved; the default is used

    small = await quote(admin, lead, stand_type="RAW_ISLAND", width_m="3", length_m="5")
    assert small.status_code == 422
    assert small.json()["error"]["fields"]["area_sqm"] == "A raw space stand is at least 18 sqm."
    q = (
        await quote(
            admin, lead, stand_type="SHELL_THREE_SIDE", width_m="3", length_m="3",
            complimentary_sqm="0",
        )
    ).json()  # fmt: skip
    assert q["includes"].startswith("Wall panels")
    assert [t["label"] for t in q["terms"]] == ["Booking Fee", "First Payment", "Last Payment"]
    raw = (await quote(admin, lead, issued_on="2026-11-15")).json()
    assert raw["includes"].startswith("Floor space")
    assert [(t["label"], t["percent"]) for t in raw["terms"]] == [
        ("Initial Payment", "80"), ("Final Payment", "20"),
    ]  # fmt: skip
    late = (await quote(admin, lead, issued_on="2027-03-01")).json()
    assert [t["label"] for t in late["terms"]] == ["Full Payment"]

    legacy = await quote(admin, lead, stand_type="RAW")
    assert legacy.status_code == 422

    pdf = await admin.get(f"/api/v1/quotations/{q['id']}/pdf")
    assert pdf.status_code == 200
    # A second sales person signs their own.
    _, other = await actor(RoleGrant("EXHIBITION_ADMIN", "EDITION", edition.id))
    assert (await quote(other, lead)).json()["error"]["code"] == "SIGNATURE_REQUIRED"
    await sign(other, "Second Sales")
    made = (await quote(other, lead)).json()
    stored = await _letter(made["id"])
    assert (stored["signer_name"], stored["signer_title"]) == ("Second Sales", "Sales & Marketing")


async def test_pph_comes_off_the_total() -> None:
    """Owner request 2026-12-09, PT. Dylan's INATEX sheet: 18 sqm raw space, early bird 15%,
    VAT 12% of 11/12, PPh 10% withheld: total after tax = cost + VAT - PPh."""
    edition, admin, lead = await setup(pph_rate="10")
    settings = (await admin.get(url(edition))).json()
    assert settings["pph_rate"] == "10.00"
    body = {
        "width_m": "3", "length_m": "6", "complimentary_sqm": "0",
        "discounts": [{"label": "Early Bird Discount", "percent": "15"}],
        "issued_on": "2026-10-19",
    }  # fmt: skip
    r = await quote(admin, lead, **body)
    assert r.status_code == 201, r.text
    q = r.json()
    assert (q["cost_amount"], q["vat_amount"], q["pph_rate"], q["pph_amount"]) == (
        "77265000.00", "8499150.00", "10.00", "7726500.00",
    )  # fmt: skip
    assert q["total_amount"] == "78037650.00"
    assert [t["amount"] for t in q["terms"]][:2] == ["23411295.00", "39018825.00"]
    pdf = await admin.get(f"/api/v1/quotations/{q['id']}/pdf")
    assert pdf.status_code == 200

    # Off for one quotation, and off by default in USD.
    off = (await quote(admin, lead, **body, pph=False)).json()
    assert (off["pph_amount"], off["total_amount"]) == ("0.00", "85764150.00")
    usd = (await quote(admin, lead, **body, currency="USD")).json()
    assert (usd["pph_rate"], usd["pph_amount"]) == ("0.00", "0.00")

    # A rounded price: the cost, VAT, and PPh follow, and still add up to it.
    r = await quote(admin, lead, **body, rounded_total="78000000")
    assert r.status_code == 201, r.text
    q = r.json()
    cost, vat, pph = (Decimal(q[k]) for k in ("cost_amount", "vat_amount", "pph_amount"))
    assert cost + vat - pph == Decimal(q["total_amount"]) == Decimal(78000000)
    assert abs(pph - cost / 10) < 1
    assert Decimal(q["rounding_amount"]) == cost - Decimal("77265000")


async def _letter(quotation_id: str) -> dict[str, Any]:
    from sqlalchemy import select

    from app.core.db import get_sessionmaker
    from app.modules.quotations.models import ExhibitorQuotation

    async with get_sessionmaker()() as session:
        letter = await session.scalar(
            select(ExhibitorQuotation.letter).where(ExhibitorQuotation.id == quotation_id)
        )
    return dict(letter or {})
