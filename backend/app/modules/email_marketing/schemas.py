import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator

from app.core.validation import Email
from app.modules.email_marketing.html_content import clean_html
from app.modules.mail.schemas import EmailAccountOut

WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
]
Country = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
MemberEmails = Annotated[list[Email], Field(max_length=500)]


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WorkspaceName
    country: Country | None = None
    exhibition_id: uuid.UUID | None = None
    member_emails: MemberEmails = Field(default_factory=list)


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: WorkspaceName | None = None
    country: Country | None = None
    exhibition_id: uuid.UUID | None = None
    member_emails: MemberEmails | None = None

    @model_validator(mode="after")
    def validate_required_fields(self) -> Self:
        for field in ("name", "member_emails"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    country: str | None
    exhibition_id: uuid.UUID | None
    member_emails: list[str] | None = None


class ArtworkCell(BaseModel):
    src: HttpUrl
    width: int = Field(ge=1, le=2400)
    alt: str = Field(default="", max_length=500)
    href: HttpUrl | None = None
    unsubscribe: bool = False


class TemplateBlock(BaseModel):
    kind: Literal["heading", "paragraph", "button", "image", "divider", "artwork", "html"] = (
        "paragraph"
    )
    text: str = Field(default="", max_length=4000)
    url: HttpUrl | None = None
    link_url: HttpUrl | None = None
    html: str | None = Field(default=None, max_length=200000)
    align: Literal["left", "center", "right"] = "left"
    color: Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")] = "#222222"
    size: int = Field(default=16, ge=12, le=56)
    bold: bool = False
    italic: bool = False
    cells: list[ArtworkCell] | None = Field(default=None, min_length=1, max_length=12)

    @model_validator(mode="after")
    def require_content(self) -> Self:
        if self.kind in ("button", "image") and not self.url:
            raise ValueError("Enter an HTTP or HTTPS URL.")
        if self.kind == "html":
            self.html = clean_html(self.html or "")[0]
        if self.kind == "artwork" and not self.cells:
            raise ValueError("An artwork row requires at least one image.")
        if self.kind != "artwork" and self.cells:
            raise ValueError("Image cells require an artwork row.")
        return self


Subject = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\r\n]+$"),
]


class TemplateIn(BaseModel):
    name: WorkspaceName
    subject: Subject
    subjects: list[Subject] = Field(default_factory=list, max_length=20)
    blocks: list[TemplateBlock] = Field(min_length=1, max_length=50)


class TemplateOut(TemplateIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class GroupIn(BaseModel):
    name: WorkspaceName


class GroupOut(GroupIn):
    id: uuid.UUID
    count: int


class LeadUpdate(BaseModel):
    name: WorkspaceName
    opted_in: bool
    group_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class LeadCreate(LeadUpdate):
    email: Email


class MarketingLeadOut(LeadUpdate):
    id: uuid.UUID
    email: str
    unsubscribed: bool


class LeadsOut(BaseModel):
    total: int
    items: list[MarketingLeadOut]
    groups: list[GroupOut]


class CampaignIn(BaseModel):
    name: WorkspaceName
    template_id: uuid.UUID
    group_id: uuid.UUID


class CampaignOut(CampaignIn):
    id: uuid.UUID
    subject: str
    status: Literal["Draft", "Sending", "Sent", "Completed with failures"]
    total: int
    sent: int
    failed: int
    cancelled: int
    pending: int
    # Opens are an estimate (images loaded); bounces are read from the SMTP mailbox.
    opened: int = 0
    clicked: int = 0
    bounced: int = 0


class RecipientOut(BaseModel):
    email: str
    status: str
    sent_at: datetime | None
    opened_at: datetime | None = None
    open_count: int = 0
    clicked_at: datetime | None = None
    click_count: int = 0
    bounce_type: Literal["HARD", "SOFT"] | None = None
    bounce_detail: str | None = None


class CampaignReport(BaseModel):
    campaign: CampaignOut
    recipients: list[RecipientOut]


class SmtpConfig(BaseModel):
    account_id: uuid.UUID | None


class SmtpSetup(SmtpConfig):
    accounts: list[EmailAccountOut]


class HTMLInput(BaseModel):
    html: str = Field(max_length=200000)


class PeriodReport(BaseModel):
    total: int
    sent: int
    failed: int
    pending: int
    cancelled: int
    opened: int
    clicks: int
    daily_limit: int
    daily_used: int
    daily_remaining: int


class BlockedEmail(BaseModel):
    email: str
    name: str
    blocked_at: datetime
    source: Literal["Manual", "Delivery failure"]


class LeadImportIssue(BaseModel):
    row: int
    message: str


class LeadImportResult(BaseModel):
    created: int = 0
    existing: int = 0
    duplicates: int = 0
    invalid: int = 0
    added_to_group: int = 0
    issues: list[LeadImportIssue] = Field(default_factory=list)


class BlockedEmailInput(BaseModel):
    email: Email


class BlockedImportResult(BaseModel):
    added: int
    existing: int
    duplicates: int
    invalid: int
    issues: list[LeadImportIssue]
