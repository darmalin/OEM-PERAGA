import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.pagination import PageParams
from app.modules.exhibitions.schemas import Country
from app.modules.exhibitors.rules import (
    PaymentMethod,
    PaymentState,
    PaymentStatus,
    SalesStage,
    TaxIdType,
)
from app.modules.visitors.schemas import Website

Salutation = Literal["Mr.", "Ms."]


class ExhibitorLeadFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str | None = Field(default=None, max_length=300)
    salutation: Salutation | None = None
    contact_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=50)
    product_categories: str | None = Field(default=None, max_length=2000)
    booth_preference: str | None = Field(default=None, max_length=2000)
    budget_estimate: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    notes: str | None = Field(default=None, max_length=5000)
    exhibitor_code: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=120)
    post_code: str | None = Field(default=None, max_length=20)
    country: Country | None = None
    fax: str | None = Field(default=None, max_length=50)
    notification_email: str | None = Field(default=None, max_length=320)
    job_title: str | None = Field(default=None, max_length=200)
    website: Website = Field(default=None, max_length=500)
    intended_exhibits: str | None = Field(default=None, max_length=5000)
    lead_owner_id: uuid.UUID | None = None


class ExhibitorLeadCreateIn(ExhibitorLeadFields):
    edition_id: uuid.UUID
    company_name: str = Field(max_length=300)
    contact_name: str = Field(max_length=200)
    email: str = Field(max_length=320)


class LeadCopyIn(BaseModel):
    """Leads of another edition to copy into `edition_id` as new leads; no ids copies all."""

    model_config = ConfigDict(extra="forbid")

    source_edition_id: uuid.UUID
    edition_id: uuid.UUID
    lead_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def _two_editions(self) -> "LeadCopyIn":
        if self.source_edition_id == self.edition_id:
            raise ValueError("Choose another edition to copy from.")
        return self


class LeadCopySkippedOut(BaseModel):
    lead_id: uuid.UUID
    company_name: str
    email: str
    reason: str


class LeadCopyOut(BaseModel):
    copied: int
    skipped: list[LeadCopySkippedOut]


class ExhibitorLeadUpdateIn(ExhibitorLeadFields):
    version: int


class StageChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # EXHIBITOR is reached through the convert step (phase 4); here only back from WON.
    stage: Literal[
        SalesStage.LEAD,
        SalesStage.OPPORTUNITY,
        SalesStage.EXHIBITOR,
        SalesStage.WON,
        SalesStage.LOST,
    ]
    lost_reason: str | None = Field(default=None, max_length=2000)
    version: int


class ExhibitorLeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    edition_id: uuid.UUID
    company_name: str
    salutation: str | None
    contact_name: str
    email: str
    phone: str | None
    phone_normalized: str | None
    product_categories: str | None
    booth_preference: str | None
    budget_estimate: Decimal | None
    notes: str | None
    exhibitor_code: str | None
    address: str | None
    city: str | None
    post_code: str | None
    country: str | None
    fax: str | None
    notification_email: str | None
    job_title: str | None
    website: str | None
    intended_exhibits: str | None
    stage: SalesStage
    lost_reason: str | None
    qualified_at: datetime | None
    converted_at: datetime | None
    booth_id: uuid.UUID | None
    booth_code: str | None = None
    booth_assigned_at: datetime | None
    booth_price: Decimal | None  # agreed price, in booth_price_currency
    booth_price_currency: str | None = None
    booth_list_price: Decimal | None = None  # the booth's own price, in booth_currency
    booth_currency: str | None = None
    lead_owner_id: uuid.UUID | None
    lead_owner_name: str | None = None
    created_at: datetime
    updated_at: datetime
    version: int


SortParam = Literal[
    "created_at", "-created_at", "updated_at", "-updated_at", "company_name", "-company_name",
]  # fmt: skip


class ExhibitorLeadListParams(PageParams):
    edition_id: uuid.UUID
    q: str | None = Field(default=None, max_length=200)
    stage: list[SalesStage] | None = None
    lead_owner_id: uuid.UUID | None = None
    sort: SortParam = "-updated_at"


class NewBoothIn(BaseModel):
    """A booth typed in while choosing one; it is added to the edition's booth list."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=30)
    hall: str | None = Field(default=None, max_length=100)
    area_sqm: Decimal = Field(gt=0, max_digits=8, decimal_places=2)
    price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class BoothAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booth_id: uuid.UUID | None = None  # None (and no new_booth) releases the booth
    new_booth: NewBoothIn | None = None
    # Agreed price; omitted keeps the current one, or takes the list price of a new choice.
    price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    version: int

    @model_validator(mode="after")
    def _one_booth(self) -> "BoothAssignIn":
        if self.booth_id is not None and self.new_booth is not None:
            raise ValueError("Choose a booth or add a new one, not both.")
        return self


# --- booths ------------------------------------------------------------------------------

Currency = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{3}$", to_upper=True)]


class BoothFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, max_length=30)
    hall: str | None = Field(default=None, max_length=100)
    area_sqm: Decimal | None = Field(default=None, gt=0, max_digits=8, decimal_places=2)
    price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    currency: Currency | None = None
    is_active: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)


class BoothCreateIn(BoothFields):
    edition_id: uuid.UUID
    code: str = Field(max_length=30)
    area_sqm: Decimal = Field(gt=0, max_digits=8, decimal_places=2)
    price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    currency: Currency | None = None  # edition default currency when omitted


class BoothUpdateIn(BoothFields):
    version: int


class BoothOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    edition_id: uuid.UUID
    code: str
    hall: str | None
    area_sqm: Decimal
    price: Decimal
    currency: str
    is_active: bool
    notes: str | None
    is_available: bool = True
    # The holder is shown only to callers with edition-wide access (sales may hold OWNED scope).
    exhibitor_lead_id: uuid.UUID | None = None
    exhibitor_company_name: str | None = None
    created_at: datetime
    updated_at: datetime
    version: int


class BoothListParams(PageParams):
    edition_id: uuid.UUID
    q: str | None = Field(default=None, max_length=100)
    available: bool | None = None
    include_inactive: bool = False


# --- convert and invitations (staff) -----------------------------------------------------


class ConvertIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int


LinkPurpose = Literal["INVITATION", "PASSWORD_RESET"]


class InvitationOut(BaseModel):
    """The raw link is shown once; only its hash is stored. INVITATION for an account without a
    password, PASSWORD_RESET for one that has a password (shorter lifetime)."""

    url: str
    expires_at: datetime
    purpose: LinkPurpose = "INVITATION"


class PortalAccountOut(BaseModel):
    """The lead's portal account as staff see it; never the hashes."""

    email: str
    is_active: bool
    has_password: bool
    activated_at: datetime | None
    last_login_at: datetime | None
    link_expires_at: datetime | None


class PortalAccountUpdateIn(BaseModel):
    """A target state, not a form edit: no version, since every sign-in bumps the account's
    version and disabling must not fail because the exhibitor just signed in."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class ConvertOut(BaseModel):
    lead: ExhibitorLeadOut
    contract_number: str
    # PASSWORD_RESET when the account already has a password (an exhibitor from another edition).
    invitation: InvitationOut


class ContractFieldsIn(BaseModel):
    """What the exhibitor fills in while the contract is DRAFT. Empty text clears a field."""

    model_config = ConfigDict(extra="forbid")

    pic_salutation: Salutation | None = None
    pic_name: str | None = Field(default=None, max_length=200)
    pic_job_title: str | None = Field(default=None, max_length=200)
    pic_phone: str | None = Field(default=None, max_length=50)
    company_address: str | None = Field(default=None, max_length=2000)
    tax_id_type: TaxIdType | None = None
    tax_id: str | None = Field(default=None, max_length=30)
    # The Application and Contract Form's company details, kept on the lead.
    country: Country | None = None
    city: str | None = Field(default=None, max_length=120)
    post_code: str | None = Field(default=None, max_length=20)
    notification_email: str | None = Field(default=None, max_length=320)
    website: Website = Field(default=None, max_length=500)
    intended_exhibits: str | None = Field(default=None, max_length=5000)
    version: int


class ContractUpdateIn(ContractFieldsIn):
    """Staff edit: the exhibitor's fields plus the booth price and the discount."""

    discount_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    booth_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class ContractReopenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)
    version: int


class ContractTerm(BaseModel):
    """A payment term from the accepted quotation."""

    label: str
    percent: Decimal
    due_on: date | None = None
    amount: Decimal


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    edition_id: uuid.UUID
    exhibitor_lead_id: uuid.UUID
    contract_number: str | None
    pic_salutation: str | None = None
    pic_name: str | None
    pic_job_title: str | None = None
    pic_phone: str | None = None
    company_address: str | None
    tax_id_type: str | None = None
    tax_id: str | None
    has_tax_id_file: bool = False
    tax_id_file_name: str | None = None
    booth_price: Decimal
    discount_amount: Decimal
    vat_rate: Decimal = Decimal(0)
    vat_base_num: int = 11
    vat_base_den: int = 12
    vat_amount: Decimal = Decimal(0)
    pph_rate: Decimal = Decimal(0)
    pph_amount: Decimal = Decimal(0)
    total_amount: Decimal | None
    currency: str
    payment_terms: list[ContractTerm] = Field(default_factory=list)
    quotation_id: uuid.UUID | None = None
    quotation_number: str | None = None
    status: str
    signed_at: datetime | None
    signed_file_name: str | None
    version: int
    updated_at: datetime
    company_name: str = ""
    booth_code: str | None = None
    form: "ContractFormOut | None" = None


class FormDiscountOut(BaseModel):
    label: str
    percent: Decimal | None
    amount: Decimal


class ContractFormOut(BaseModel):
    """The rest of the Application and Contract Form: the lead's company details, and the booth
    as the accepted quotation (or else the booth) describes it."""

    email: str
    notification_email: str | None
    website: str | None
    intended_exhibits: str | None
    country: str | None
    city: str | None
    post_code: str | None
    stand_type: str | None = None
    stand_label: str | None = None
    width_m: Decimal | None = None
    length_m: Decimal | None = None
    area_sqm: Decimal | None = None
    stand_rate: Decimal | None = None
    raw_rate: Decimal | None = None
    discounts: list[FormDiscountOut] = Field(default_factory=list)
    includes: str | None = None


ContractOut.model_rebuild()


class PaymentCreateIn(BaseModel):
    """One installment as the exhibitor paid it. Recorded PENDING, verified by hand."""

    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    paid_on: date
    method: PaymentMethod
    reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)


class PaymentReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal[PaymentStatus.VERIFIED, PaymentStatus.REJECTED]
    notes: str | None = Field(default=None, max_length=2000)
    version: int


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    contract_id: uuid.UUID | None  # a payment is for the contract or for one order
    order_id: uuid.UUID | None = None
    amount: Decimal
    paid_on: date
    method: str
    reference: str | None
    status: str
    has_proof: bool = False
    proof_names: list[str] = []  # file names, in upload order; download by 1-based number
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    notes: str | None
    created_at: datetime
    version: int


class PaymentTotals(BaseModel):
    total_amount: Decimal
    currency: str
    verified_amount: Decimal
    pending_amount: Decimal
    outstanding_amount: Decimal
    payment_state: PaymentState


class PaymentsOut(PaymentTotals):
    items: list[PaymentOut]


class PortalPaymentOut(BaseModel):
    """What the exhibitor sees of a payment: no internal notes, no reviewer."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    amount: Decimal
    paid_on: date
    method: str
    reference: str | None
    status: str
    reviewed_at: datetime | None


class PortalPaymentsOut(PaymentTotals):
    items: list[PortalPaymentOut]


class LeadOwnerParams(BaseModel):
    edition_id: uuid.UUID


class LeadOwnerOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class LeadOwnersOut(BaseModel):
    """Who can own exhibitor leads of the edition (exhibitor_lead.update there), and whether the
    caller may assign them: only edition-wide access changes owners."""

    owners: list[LeadOwnerOut]
    can_assign: bool


class PipelineParams(BaseModel):
    edition_id: uuid.UUID


class StageCount(BaseModel):
    stage: SalesStage
    count: int


class PipelineMoney(BaseModel):
    """Per currency: booths can be priced in different currencies."""

    currency: str
    signed_contracts: int
    signed_value: Decimal
    verified_amount: Decimal
    pending_amount: Decimal
    outstanding_amount: Decimal
    paid_contracts: int


class PipelineOut(BaseModel):
    """Sales pipeline of one edition, counted inside the caller's lead scope."""

    stages: list[StageCount]
    draft_contracts: int
    booths_for_sale: int
    booths_held: int
    money: list[PipelineMoney]


# --- exhibitor portal --------------------------------------------------------------------


class InvitationTokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=200)


class InvitationInfoOut(BaseModel):
    email: str
    purpose: LinkPurpose


class AcceptInvitationIn(InvitationTokenIn):
    password: str = Field(max_length=200)


class PortalLoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


class PortalExhibitorOut(BaseModel):
    exhibitor_lead_id: uuid.UUID
    edition_id: uuid.UUID
    edition_name: str
    edition_start_date: date
    edition_end_date: date
    venue_name: str | None = None
    company_name: str
    booth_code: str | None
    contract_number: str | None
    contract_status: str | None
    payment_state: PaymentState | None = None
    # Past edition: its order forms and orders are kept but not shown in the portal.
    order_forms_hidden: bool = False


class PortalMeOut(BaseModel):
    account_id: uuid.UUID
    email: str
    csrf_token: str
    exhibitors: list[PortalExhibitorOut]
    whatsapp: str | None = None  # the organizer's WhatsApp number, digits only


# --- PICs (owner request 2026-12-07) -----------------------------------------------------


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    salutation: Salutation | None = None
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=200)


class ContactUpdateIn(ContactIn):
    version: int


class ContactOut(BaseModel):
    """A PIC. The main one is the lead's own contact: id None, version of the lead."""

    id: uuid.UUID | None
    exhibitor_lead_id: uuid.UUID
    is_primary: bool
    salutation: str | None
    name: str
    email: str | None
    phone: str | None
    job_title: str | None
    version: int


class ContactListParams(PageParams):
    edition_id: uuid.UUID
    q: str | None = Field(default=None, max_length=200)


class ContactRowOut(ContactOut):
    """A PIC in the list of every PIC of an edition."""

    company_name: str
    stage: SalesStage
