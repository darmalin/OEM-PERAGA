"""Quotation rules: stand types, statuses, numbering, and the price calculation of the sales team's
Excel quotation (docs/EXHIBITOR_QUOTATIONS.md "Calculation")."""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any


class StandType(StrEnum):
    """Raw space (floor only) or shell scheme, by how many sides are open (owner request
    2026-12-07). RAW and SHELL are the older two, kept for quotations made with them."""

    RAW_ONE_SIDE = "RAW_ONE_SIDE"
    RAW_TWO_SIDE = "RAW_TWO_SIDE"
    RAW_THREE_SIDE = "RAW_THREE_SIDE"
    RAW_ISLAND = "RAW_ISLAND"
    SHELL_ONE_SIDE = "SHELL_ONE_SIDE"
    SHELL_TWO_SIDE = "SHELL_TWO_SIDE"
    SHELL_THREE_SIDE = "SHELL_THREE_SIDE"
    SHELL_ISLAND = "SHELL_ISLAND"
    RAW = "RAW"
    SHELL = "SHELL"


LEGACY_STANDS = (StandType.RAW, StandType.SHELL)
STANDS = tuple(t for t in StandType if t not in LEGACY_STANDS)
_SIDES = {"ONE_SIDE": "ONE SIDE OPEN", "TWO_SIDE": "TWO SIDE OPEN",
          "THREE_SIDE": "THREE SIDE OPEN", "ISLAND": "ISLAND"}  # fmt: skip


def is_shell(stand: StandType) -> bool:
    return stand.startswith("SHELL")


def raw_of(stand: StandType) -> StandType:
    """The raw space with the same open sides: a percent discount is a share of its price."""
    return StandType(stand.replace("SHELL", "RAW", 1))


def stand_label(stand: StandType) -> str:
    """`RAW SPACE TWO SIDE OPEN`, as printed."""
    kind, _, sides = stand.partition("_")
    base = "SHELL SCHEME" if kind == "SHELL" else "RAW SPACE"
    return f"{base} {_SIDES[sides]}" if sides else base


class QuotationStatus(StrEnum):
    ISSUED = "ISSUED"
    SUPERSEDED = "SUPERSEDED"  # replaced by a revision
    ACCEPTED = "ACCEPTED"
    CANCELLED = "CANCELLED"


# What the price includes, as on the Application and Contract Form (owner request 2026-12-07).
DEFAULT_RAW_INCLUDES = "Floor space, listing in show directory and visitor invitation flyers."
DEFAULT_SHELL_INCLUDES = (
    "Wall panels, fascia with company's name, lighting, power point, carpet, lockable cabinet,"
    " chairs, round table, wastepaper basket, listing in directory, visitor invitation flyers"
    " and booth cleaning."
)
# Smallest stand sold, by kind, for new settings (the form's "min. 18 sqm" and "min. 9 sqm").
DEFAULT_RAW_MIN_SQM = Decimal(18)
DEFAULT_SHELL_MIN_SQM = Decimal(9)
DEFAULT_TERMS: list[dict[str, object]] = [
    {"label": "Booking Fee", "percent": Decimal(30), "due_on": None},
    {"label": "First Payment", "percent": Decimal(50), "due_on": None},
    {"label": "Last Payment", "percent": Decimal(20), "due_on": None},
]
CENT = Decimal("0.01")
HUNDRED = Decimal(100)
ROMAN_MONTHS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def terms_for(
    default: list[dict[str, Any]], schedules: list[dict[str, Any]], issued_on: date
) -> list[dict[str, Any]]:
    """The terms of the latest schedule started by the quotation date, else the default ones
    (e.g. 30/50/20 before 1 November, 80/20 after, 100% after 1 February)."""
    started = [s for s in schedules if date.fromisoformat(str(s["starts_on"])) <= issued_on]
    if not started:
        return default
    return list(max(started, key=lambda s: str(s["starts_on"]))["terms"])


def quotation_number(seq: int, company_code: str, code: str, issued_on: date) -> str:
    """`112/PNJS/IIT/VII/2026`: running number / company / code / month in Roman / year."""
    return f"{seq}/{company_code}/{code}/{ROMAN_MONTHS[issued_on.month - 1]}/{issued_on.year}"


# The first discount's names (owner request 2026-12-06); a second discount takes any name.
DISCOUNT_LABELS = ("Discount", "Early Bird Discount", "Special Discount")


@dataclass(frozen=True)
class Discount:
    """A share of the raw space cost (percent), or a fixed amount."""

    label: str
    percent: Decimal | None
    amount: Decimal | None = None


@dataclass(frozen=True)
class Term:
    """A share of what the fixed terms leave (percent), or a fixed amount."""

    label: str
    percent: Decimal | None
    due_on: date | None
    amount: Decimal | None = None


@dataclass(frozen=True)
class Amounts:
    area_sqm: Decimal
    charged_sqm: Decimal
    gross_amount: Decimal  # charged sqm x stand rate
    discount_amounts: tuple[Decimal, ...]  # one per discount
    discount_amount: Decimal  # their sum
    rounding_amount: Decimal  # what a rounded total adds to the cost (negative: takes off)
    cost_amount: Decimal  # gross - discounts + rounding, the tax base before the 11/12 factor
    vat_amount: Decimal
    pph_amount: Decimal  # withheld by the exhibitor, taken off the total
    total_amount: Decimal
    term_amounts: tuple[Decimal, ...]
    term_percents: tuple[Decimal, ...]  # each term's share of the total, as printed


def compute(
    *,
    width_m: Decimal | None,
    length_m: Decimal | None,
    area_sqm: Decimal | None,
    complimentary_sqm: Decimal,
    stand_rate: Decimal,
    raw_rate: Decimal,
    discounts: list[Discount],
    vat_rate: Decimal,
    vat_base_num: int,
    vat_base_den: int,
    vat_amount: Decimal | None = None,
    pph_rate: Decimal = Decimal(0),
    rounded_total: Decimal | None = None,
    terms: list[Term],
    package_price: Decimal | None = None,
    package_qty: int = 1,
) -> Amounts:
    """The Excel sheet's arithmetic. The area is width x length unless given; a percent discount
    is a share of the raw space cost even for shell scheme; VAT is vat_rate % of cost x num/den
    (12% of 11/12 for IDR) unless typed in. PPh (income tax on renting the space, 10%) is
    pph_rate % of the cost, withheld by the exhibitor, so it comes off the total. A rounded total
    sets the total: the VAT, the PPh, and the cost follow from it, the cost's change shown as
    rounding. Fixed terms are taken first; the percent
    terms share the rest, the last one taking the rounding remainder.

    A package quotation (the bazaar and by-the-booth forms) prices whole booths: the gross is the
    package price times the quantity, and a percent discount is a share of that gross, since a
    package has no raw space rate of its own. `area_sqm` is the package area times the quantity.
    """
    area = money(
        area_sqm if area_sqm is not None else (width_m or Decimal(0)) * (length_m or Decimal(0))
    )
    charged = money(area - complimentary_sqm)
    if package_price is not None:
        gross = money(package_price * package_qty)
        discount_base = gross
    else:
        gross = money(charged * stand_rate)
        discount_base = charged * raw_rate
    cuts = tuple(
        money(discount_base * d.percent / HUNDRED) if d.percent is not None
        else money(d.amount or Decimal(0))
        for d in discounts
    )  # fmt: skip
    discount = sum(cuts, Decimal(0))
    cost = gross - discount
    factor = Decimal(vat_base_num) / Decimal(vat_base_den) * vat_rate / HUNDRED
    withheld = pph_rate / HUNDRED
    rounding = Decimal(0)
    if rounded_total is not None:
        target = money(rounded_total)
        # total = cost + VAT - PPh; solve for the cost, then let it take the cents left over.
        if vat_amount is not None:
            vat = money(vat_amount)
            estimate = (target - vat) / (1 - withheld)
        else:
            estimate = target / (1 + factor - withheld)
            vat = money(estimate * factor)
        pph = money(estimate * withheld)
        rounding = target - vat + pph - cost
        cost += rounding
    else:
        vat = money(vat_amount) if vat_amount is not None else money(cost * factor)
        pph = money(cost * withheld)
    total = cost + vat - pph

    fixed = sum((t.amount or Decimal(0) for t in terms if t.percent is None), Decimal(0))
    rest = total - fixed
    shared = [i for i, t in enumerate(terms) if t.percent is not None]
    amounts = [money(t.amount or Decimal(0)) for t in terms]
    for i in shared[:-1]:
        amounts[i] = money(rest * (terms[i].percent or Decimal(0)) / HUNDRED)
    if shared:
        amounts[shared[-1]] = rest - sum((amounts[i] for i in shared[:-1]), Decimal(0))
    # With a fixed term, a percent term is a share of the rest; print each one's share of the
    # total instead, so the column adds up to 100% for the reader.
    percents = tuple(
        t.percent if t.percent is not None and not fixed
        else (money(a * HUNDRED / total) if total else Decimal(0))
        for t, a in zip(terms, amounts, strict=True)
    )  # fmt: skip
    return Amounts(
        area_sqm=area,
        charged_sqm=charged,
        gross_amount=gross,
        discount_amounts=cuts,
        discount_amount=discount,
        rounding_amount=rounding,
        cost_amount=cost,
        vat_amount=vat,
        pph_amount=pph,
        total_amount=total,
        term_amounts=tuple(amounts),
        term_percents=percents,
    )
