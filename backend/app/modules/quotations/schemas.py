"""Quotation API shapes (docs/EXHIBITOR_QUOTATIONS.md)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.quotations.rules import LEGACY_STANDS, QuotationStatus, StandType

Currency = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{3}$", to_upper=True)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Sqm = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=20, pattern=r"^[A-Za-z0-9-]+$"
    ),
]


class Rate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Currency
    stand_type: StandType
    rate: Money  # per sqm


class PackageIn(BaseModel):
    """A show sold by whole booth rather than per sqm (INA2027 BAZAR and BYB)."""

    model_config = ConfigDict(extra="forbid")

    code: Code
    label: str = Field(min_length=1, max_length=100)
    stand_type: StandType
    width_m: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)]
    length_m: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)]
    currency: Currency
    price: Money  # of one package

    @model_validator(mode="after")
    def _check(self) -> "PackageIn":
        if self.stand_type in LEGACY_STANDS:
            raise ValueError("Choose the stand with its open sides, e.g. raw space one side open.")
        return self


class PackageOut(BaseModel):
    code: str
    label: str
    stand_type: StandType
    width_m: Decimal
    length_m: Decimal
    currency: str
    price: Decimal


class TermIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=60)
    percent: Annotated[Decimal, Field(gt=0, le=100, max_digits=5, decimal_places=2)]
    due_on: date | None = None


def _terms_total(terms: "list[TermIn] | list[QuotationTermIn]") -> None:
    """Percent terms share what the fixed ones leave, so they add up to 100% among them."""
    shares = [t.percent for t in terms if t.percent is not None]
    if shares and sum(shares, Decimal(0)) != 100:
        raise ValueError("The percentage terms must add up to 100%.")


class QuotationTermIn(BaseModel):
    """A term of one quotation: a percentage, or a fixed amount (owner request 2026-12-06)."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=60)
    percent: Annotated[Decimal, Field(gt=0, le=100, max_digits=5, decimal_places=2)] | None = None
    amount: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)] | None = None
    due_on: date | None = None

    @model_validator(mode="after")
    def _one(self) -> "QuotationTermIn":
        if (self.percent is None) == (self.amount is None):
            raise ValueError("Give each term a percentage or an amount.")
        return self


class DiscountIn(BaseModel):
    """A percentage of the raw space cost, or a fixed amount."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=60)
    percent: Annotated[Decimal, Field(gt=0, le=100, max_digits=5, decimal_places=2)] | None = None
    amount: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)] | None = None

    @model_validator(mode="after")
    def _one(self) -> "DiscountIn":
        if (self.percent is None) == (self.amount is None):
            raise ValueError("Give each discount a percentage or an amount.")
        return self


class DiscountOut(BaseModel):
    label: str
    percent: Decimal | None
    amount: Decimal


# --- settings ----------------------------------------------------------------------------


class TermSchedule(BaseModel):
    """Terms for quotations dated on or after `starts_on`."""

    model_config = ConfigDict(extra="forbid")

    starts_on: date
    terms: list[TermIn] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _check(self) -> "TermSchedule":
        _terms_total(self.terms)
        return self


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Code
    company_code: Code = "PNJS"
    start_number: int = Field(default=1, ge=1, le=999_999)
    place: str = Field(default="Jakarta", min_length=1, max_length=100)
    letter_name: str | None = Field(default=None, max_length=500)
    event_text: str | None = Field(default=None, max_length=500)
    rates: list[Rate] = Field(default_factory=list, max_length=20)
    packages: list[PackageIn] = Field(default_factory=list, max_length=50)
    # Currencies whose price already includes VAT, e.g. ["USD"] for the USD forms.
    vat_included_currencies: list[Currency] = Field(default_factory=list, max_length=10)
    # Printed beside the rate table, e.g. the double deck's extra 50% of raw space.
    rate_notes: str | None = Field(default=None, max_length=1000)
    raw_includes: str | None = Field(default=None, max_length=1000)
    shell_includes: str | None = Field(default=None, max_length=1000)
    raw_min_sqm: Sqm = Decimal(18)
    shell_min_sqm: Sqm = Decimal(9)
    discount_label: str = Field(default="Special Discount", min_length=1, max_length=60)
    vat_rate: Percent = Decimal(12)
    vat_base_num: int = Field(default=11, ge=1, le=100)
    vat_base_den: int = Field(default=12, ge=1, le=100)
    pph_rate: Annotated[Decimal, Field(ge=0, lt=100, max_digits=5, decimal_places=2)] = Decimal(10)
    terms: list[TermIn] = Field(default_factory=list, max_length=10)
    term_schedules: list["TermSchedule"] = Field(default_factory=list, max_length=5)
    signer_name: str | None = Field(default=None, max_length=200)
    signer_title: str | None = Field(default=None, max_length=200)
    version: int | None = None  # None creates; otherwise the version being edited

    @model_validator(mode="after")
    def _check(self) -> "SettingsIn":
        if self.vat_base_num > self.vat_base_den:
            raise ValueError("The tax base cannot be more than 1 (e.g. 11/12).")
        _terms_total(self.terms)
        starts = [t.starts_on for t in self.term_schedules]
        if len(starts) != len(set(starts)):
            raise ValueError("One set of terms per start date.")
        pairs = [(r.currency, r.stand_type) for r in self.rates]
        if len(pairs) != len(set(pairs)):
            raise ValueError("One rate per currency and stand type.")
        packages = [(p.code, p.currency) for p in self.packages]
        if len(packages) != len(set(packages)):
            raise ValueError("One package per code and currency.")
        if len(self.vat_included_currencies) != len(set(self.vat_included_currencies)):
            raise ValueError("Name each currency once.")
        return self


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    exists: bool = True  # False: not saved yet, these are the defaults
    edition_id: uuid.UUID
    code: str | None
    company_code: str
    start_number: int
    next_number: int | None = None  # what the next quotation this year will get
    place: str
    letter_name: str | None
    event_text: str | None
    rates: list[Rate]
    packages: list[PackageOut]
    vat_included_currencies: list[str]
    rate_notes: str | None
    raw_includes: str | None
    shell_includes: str | None
    raw_min_sqm: Decimal
    shell_min_sqm: Decimal
    discount_label: str
    vat_rate: Decimal
    vat_base_num: int
    vat_base_den: int
    pph_rate: Decimal
    terms: list[TermIn]
    term_schedules: list[TermSchedule]
    signer_name: str | None
    signer_title: str | None
    has_signature: bool = False
    version: int | None = None


# --- quotations --------------------------------------------------------------------------


class QuotationIn(BaseModel):
    """What staff fill in. Omitted values come from the settings and the lead."""

    model_config = ConfigDict(extra="forbid")

    stand_type: StandType | None = None  # from the package when one is chosen
    currency: Currency | None = None  # the edition's default currency
    # A package of the settings (a whole booth); then the size comes from it.
    package_code: str | None = Field(default=None, max_length=20)
    package_qty: int = Field(default=1, ge=1, le=999)
    booth_id: uuid.UUID | None = None
    booth_code: str | None = Field(default=None, max_length=30)  # a booth not in the list yet
    width_m: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)] | None = None
    length_m: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)] | None = None
    area_sqm: Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)] | None = None
    complimentary_sqm: Sqm = Decimal(0)
    stand_rate: Money | None = None
    raw_rate: Money | None = None
    # The first takes a name from DISCOUNT_LABELS in the form, the second any name.
    discounts: list[DiscountIn] = Field(default_factory=list, max_length=2)
    vat: bool | None = None  # None: on for IDR, off for other currencies
    vat_amount: Money | None = None  # typed in instead of computed; only with VAT on
    pph: bool | None = None  # PPh withheld; None: on for IDR, off for other currencies
    rounded_total: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)] | None = None
    terms: list[QuotationTermIn] | None = None
    title: str | None = Field(default=None, max_length=200)  # printed in the Subject line
    sales_note: str | None = Field(default=None, max_length=5000)  # staff only, never printed
    issued_on: date | None = None  # today in the edition's timezone
    recipient_company: str | None = Field(default=None, max_length=300)
    recipient_address: str | None = Field(default=None, max_length=1000)
    attention: str | None = Field(default=None, max_length=200)
    includes: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    replaces_id: uuid.UUID | None = None  # a revision supersedes this quotation

    @model_validator(mode="after")
    def _check(self) -> "QuotationIn":
        if self.package_code is None:
            if self.stand_type is None:
                raise ValueError("Choose the stand, or a package.")
            if self.stand_type in LEGACY_STANDS:
                raise ValueError(
                    "Choose the stand with its open sides, e.g. raw space one side open."
                )
        # A listed booth or a package can supply the area; otherwise the size is needed.
        no_size = self.area_sqm is None and (self.width_m is None or self.length_m is None)
        if no_size and self.booth_id is None and self.package_code is None:
            raise ValueError("Enter the width and length, or the area.")
        if self.booth_id is not None and self.booth_code is not None:
            raise ValueError("Choose a listed booth or type a booth code, not both.")
        if self.terms is not None:
            _terms_total(self.terms)
        return self


class TermOut(BaseModel):
    label: str
    percent: Decimal  # share of the total, as printed
    due_on: date | None
    amount: Decimal
    fixed: bool = False  # the amount was typed in
    share: Decimal | None = None  # a percent term as typed, of what the fixed terms leave


class QuotationPreviewOut(BaseModel):
    """The summary shown before Create: every amount, nothing saved, no number taken."""

    number: str  # the number it would get now; another quotation may take it first
    issued_on: date
    recipient_company: str
    recipient_address: str | None
    attention: str | None
    stand_type: StandType
    currency: str
    package_code: str | None = None
    package_label: str | None = None
    package_qty: int = 1
    vat_included: bool = False
    booth_code: str | None
    width_m: Decimal | None
    length_m: Decimal | None
    area_sqm: Decimal
    complimentary_sqm: Decimal
    charged_sqm: Decimal
    stand_rate: Decimal
    raw_rate: Decimal
    discounts: list[DiscountOut]
    vat_rate: Decimal
    vat_manual: bool
    rounded_total: Decimal | None
    vat_base_num: int
    vat_base_den: int
    gross_amount: Decimal
    discount_amount: Decimal  # all discounts together
    rounding_amount: Decimal
    cost_amount: Decimal
    vat_amount: Decimal
    pph_rate: Decimal
    pph_amount: Decimal
    total_amount: Decimal
    terms: list[TermOut]
    includes: str | None
    notes: str | None
    title: str | None
    sales_note: str | None


class QuotationOut(QuotationPreviewOut):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    edition_id: uuid.UUID
    exhibitor_lead_id: uuid.UUID
    status: QuotationStatus
    booth_id: uuid.UUID | None
    replaces_id: uuid.UUID | None
    replaced_by_number: str | None = None
    accepted_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_by_name: str | None = None
    created_at: datetime
    version: int


class QuotationCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)
    version: int


class QuotationAcceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int


class SignerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, max_length=200)


class SignerOut(BaseModel):
    """The caller's own quotation signer; `ready` once there is a name and a signature."""

    name: str | None
    title: str | None
    has_signature: bool
    ready: bool
