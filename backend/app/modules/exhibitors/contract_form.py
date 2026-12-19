"""The Application and Contract Form as a PDF, filled in from the contract (owner request
2026-12-07): the sales team's form, with the conditions of contract after it. The exhibitor
prints it, signs and stamps it, and uploads it as the signed copy."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from app.modules.quotations.pdf import (
    BOLD,
    BOTTOM,
    INK,
    ITALIC,
    LEFT,
    REGULAR,
    RIGHT,
    TOP,
    _due,
    _money,
    _num,
    _Page,
)
from app.modules.quotations.rules import StandType, stand_label

CONDITIONS = (Path(__file__).parent / "assets" / "contract_conditions.txt").read_text()
SMALL, SMALL_LEADING = 8.5, 11.0
SHADE = (0.88, 0.9, 0.88)
ORGANIZER = "PT. Peraga Nusantara Jaya Sakti"


@dataclass
class FormData:
    """What the form prints; the service gathers it from the lead, contract, and quotation."""

    edition_name: str
    start_date: date
    end_date: date
    venue: str | None
    company: str
    contract: Any  # ExhibitorContract
    lead: Any  # ExhibitorLead
    quotation: Any | None  # the accepted ExhibitorQuotation
    booth_code: str | None
    booth_area: Decimal | None


def _dates(start: date, end: date) -> str:
    if start == end:
        return f"{start.day} {start.strftime('%B')} {start.year}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day} - {end.day} {end.strftime('%B')} {end.year}"
    return f"{start.day} {start.strftime('%B')} - {end.day} {end.strftime('%B')} {end.year}"


def _bar(p: _Page, title: str) -> None:
    p.need(40)
    p.down(0.6)
    p.c.setFillColorRGB(*SHADE)
    p.c.rect(LEFT, p.y - 4, RIGHT - LEFT, 16, stroke=0, fill=1)
    p.c.setFillColorRGB(*INK)
    p.text(LEFT + 6, title, BOLD)
    p.down(1.6)


def _row(p: _Page, label: str, value: str | None, font: str = REGULAR) -> None:
    for i, line in enumerate((value or "-").splitlines() or ["-"]):
        p.row(label if i == 0 else "", line, font)


def _company(p: _Page, d: FormData) -> None:
    c, lead = d.contract, d.lead
    _bar(p, "EXHIBITING COMPANY DETAILS")
    _row(p, "Company", d.company, BOLD)
    place = ", ".join(x for x in (lead.city, lead.post_code) if x)
    _row(p, "Address", "\n".join(x for x in (c.company_address, place) if x) or None)
    _row(p, "Country", lead.country)
    person = " ".join(x for x in (c.pic_salutation, c.pic_name) if x)
    _row(p, "Contact Person", person or None)
    _row(p, "Job Title", c.pic_job_title)
    _row(p, "Telp.", c.pic_phone)
    _row(p, "Primary E-mail", lead.email)
    _row(p, "Secondary E-mail", lead.notification_email)
    _row(p, "Website", lead.website)
    _row(p, "Intended Exhibits", lead.intended_exhibits)
    if c.tax_id:
        _row(p, c.tax_id_type or "Tax ID", c.tax_id)


def _rate_table(p: _Page, q: Any, cur: str) -> None:
    """Every rate and package of the currency, as the paper form lists its options, with the one
    this quotation used in bold and marked `*` (owner request 2026-12-13)."""
    table: dict[str, Any] = dict(q.rate_table or {})
    rates = [r for r in table.get("rates") or [] if r.get("currency") == cur]
    packages = [x for x in table.get("packages") or [] if x.get("currency") == cur]
    if not rates and not packages:
        return
    cols = (LEFT, LEFT + 205, LEFT + 275, RIGHT)
    p.need(SMALL_LEADING * 2)
    p.text(cols[0], "RATE TABLE", BOLD, SMALL)
    p.c.setFont(BOLD, SMALL)
    p.c.drawRightString(cols[1], p.y, "Rate")
    p.c.drawRightString(cols[2], p.y, "Qty")
    p.c.drawRightString(cols[3], p.y, f"Amount ({cur})")
    p.y -= SMALL_LEADING
    used = StandType(q.stand_type)
    for r in rates:
        stand = StandType(r["stand_type"])
        chosen = stand == used and not q.package_code
        font = BOLD if chosen else REGULAR
        p.need(SMALL_LEADING)
        p.text(cols[0], f"{'*' if chosen else ' '} {stand_label(stand).upper()}", font, SMALL)
        p.c.setFont(font, SMALL)
        p.c.drawRightString(cols[1], p.y, _money(r["rate"], cur))
        if chosen:
            p.c.drawRightString(cols[2], p.y, _num(q.charged_sqm))
            p.c.drawRightString(cols[3], p.y, _money(q.gross_amount, cur))
        p.y -= SMALL_LEADING
    for package in packages:
        chosen = q.package_code == package["code"]
        font = BOLD if chosen else REGULAR
        size = f"{_num(package['width_m'])}x{_num(package['length_m'])} m"
        p.need(SMALL_LEADING)
        p.text(
            cols[0],
            f"{'*' if chosen else ' '} {package['label']} ({size})",
            font,
            SMALL,
        )
        p.c.setFont(font, SMALL)
        p.c.drawRightString(cols[1], p.y, _money(package["price"], cur))
        if chosen:
            p.c.drawRightString(cols[2], p.y, _num(q.package_qty))
            p.c.drawRightString(cols[3], p.y, _money(q.gross_amount, cur))
        p.y -= SMALL_LEADING
    notes = table.get("rate_notes")
    for line in str(notes).splitlines() if notes else []:
        p.need(SMALL_LEADING)
        p.text(cols[0], line, ITALIC, SMALL)
        p.y -= SMALL_LEADING


def _booth(p: _Page, d: FormData) -> None:
    c, q, cur = d.contract, d.quotation, d.contract.currency
    _bar(p, "BOOTH RESERVATION")
    _row(p, "Booth number", d.booth_code)
    if q is not None and q.width_m and q.length_m:
        _row(p, "Dimension", f"{_num(q.width_m)} m  x  {_num(q.length_m)} m")
    area = q.area_sqm if q is not None else d.booth_area
    _row(p, "Nett area", f"{_num(area)} sqm" if area is not None else None)
    if q is not None:
        _rate_table(p, q, cur)
        if q.package_code:
            _row(p, "Package", f"{q.package_label}  x  {q.package_qty}", BOLD)
            _row(
                p,
                "Price",
                f"{_money(q.stand_rate, cur)} x {q.package_qty}  =  {_money(q.gross_amount, cur)}",
            )
        else:
            _row(p, "Stand", stand_label(StandType(q.stand_type)).upper(), BOLD)
            charged = f"{_num(q.charged_sqm)} sqm"
            if q.complimentary_sqm and Decimal(str(q.complimentary_sqm)) > 0:
                charged += (
                    f" (of {_num(q.area_sqm)} sqm, {_num(q.complimentary_sqm)} complimentary)"
                )
            _row(
                p,
                "Price",
                f"{_money(q.stand_rate, cur)} /sqm  x  {charged}  =  {_money(q.gross_amount, cur)}",
            )
        for disc in q.discounts or []:
            label = str(disc.get("label") or "Discount")
            basis = "package cost" if q.package_code else "raw space cost"
            how = f"{_num(disc['percent'])}% of {basis}, " if disc.get("percent") else ""
            _row(p, label, f"{how}- {_money(disc['amount'], cur)}")
        rounding = Decimal(str(q.rounding_amount or 0))
        if rounding:
            sign = "+" if rounding > 0 else "-"
            _row(p, "Rounding", f"{sign} {_money(abs(rounding), cur)}")
    else:
        _row(p, "Booth price", _money(c.booth_price, cur))
        if c.discount_amount:
            _row(p, "Discount", f"- {_money(c.discount_amount, cur)}")
    if Decimal(str(c.vat_amount or 0)) > 0:
        _row(p, "VAT", _money(c.vat_amount, cur))
    if Decimal(str(c.pph_amount or 0)) > 0:
        _row(p, f"PPh {_num(c.pph_rate)}%", f"- {_money(c.pph_amount, cur)}")
    total = c.total_amount if c.total_amount is not None else c.booth_price
    _row(p, "TOTAL", _money(total, cur), BOLD)
    p.down(0.3)
    taxed = Decimal(str(c.vat_amount or 0)) > 0
    # Without a quotation a foreign currency price is taken to include VAT, as before 0052.
    included = bool(q.vat_included) if q is not None else cur != "IDR"
    note = "Booth price excludes VAT." if taxed else "Booth price includes VAT." if included else ""
    if note:
        _row(p, "", note, ITALIC)
    if q is not None and q.notes:
        _row(p, "Remarks", q.notes)
    if q is not None and q.includes:
        _row(p, "", f"Includes: {q.includes}", ITALIC)


def _terms(p: _Page, d: FormData) -> None:
    terms: list[dict[str, Any]] = list(d.contract.payment_terms or [])
    if not terms:
        return
    cur = d.contract.currency
    _bar(p, "PAYMENT TERMS")
    cols = (LEFT + 16, LEFT + 180, LEFT + 230, LEFT + 380)
    for x, head in zip(cols, ("Term", "%", cur, "Due"), strict=True):
        p.text(x, head, BOLD)
    p.c.setLineWidth(0.5)
    p.c.line(LEFT + 16, p.y - 4, RIGHT, p.y - 4)
    p.down(1.3)
    for term in terms:
        p.need(14)
        p.text(cols[0], str(term.get("label") or ""))
        p.text(cols[1], f"{_num(term.get('percent'))}%")
        p.text(cols[2], _money(str(term.get("amount") or 0), cur))
        p.text(cols[3], _due(term.get("due_on")))
        p.down()


def _signatures(p: _Page, d: FormData) -> None:
    p.need(120)
    p.down(1.5)
    mid = (LEFT + RIGHT) / 2
    p.text(LEFT, "Participant", BOLD)
    p.text(mid + 20, "Organizer", BOLD)
    p.down(5)
    p.c.setLineWidth(0.5)
    p.c.line(LEFT, p.y + 13, mid - 20, p.y + 13)
    p.c.line(mid + 20, p.y + 13, RIGHT, p.y + 13)
    p.text(LEFT, "Authorized Signature & Stamp")
    p.text(mid + 20, ORGANIZER)
    p.down()
    p.text(LEFT, "Name / Date :")


def _conditions(p: _Page) -> None:
    p.c.showPage()
    p.y = TOP
    p._letterhead()
    p.text(LEFT, "CONDITION OF CONTRACT", BOLD, 11)
    p.down(1.6)
    for para in CONDITIONS.strip().split("\n\n"):
        lines = para.splitlines()
        head = lines[0]
        # "1. Allocation of Exhibit Space": a clause title; "12. This CONTRACT ...": a clause.
        if head[:1].isdigit() and not head.endswith(".") and len(head) < 60:
            p.need(SMALL_LEADING * 3)
            p.text(LEFT, head, BOLD, SMALL + 0.5)
            p.y -= SMALL_LEADING
            lines = lines[1:]
        for line in lines:
            indent = LEFT + (12 if line[:2] in {"a)", "b)", "c)", "d)", "e)", "f)", "- "} else 0)
            for part in simpleSplit(line, REGULAR, SMALL, RIGHT - indent):
                if p.y - SMALL_LEADING < BOTTOM:
                    p.c.showPage()
                    p.y = TOP
                    p._letterhead()
                p.text(indent, part, REGULAR, SMALL)
                p.y -= SMALL_LEADING
        p.y -= SMALL_LEADING * 0.6
    p.need(30)
    p.down()
    p.text(LEFT, "PRINT AND RETAIN A COPY FOR YOUR RECORDS", BOLD, SMALL)


def render(d: FormData) -> bytes:
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=A4)
    canvas.setTitle(f"Application and Contract Form {d.contract.contract_number or ''}".strip())
    canvas.setAuthor(ORGANIZER)
    p = _Page(canvas)
    p.text(LEFT, "APPLICATION AND CONTRACT FORM", BOLD, 13)
    p.right(d.edition_name, BOLD)
    p.down()
    if d.contract.contract_number:
        p.text(LEFT, f"No. {d.contract.contract_number}")
    p.right(_dates(d.start_date, d.end_date))
    p.down()
    if d.venue:
        p.right(d.venue)
        p.down()
    _company(p, d)
    _booth(p, d)
    _terms(p, d)
    _signatures(p, d)
    _conditions(p)
    canvas.showPage()
    canvas.save()
    return buf.getvalue()
