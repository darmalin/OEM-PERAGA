import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPk


class MarketingWorkspace(UUIDPk, Timestamps, Base):
    __tablename__ = "email_marketing_workspaces"

    name: Mapped[str] = mapped_column(String(160))
    country: Mapped[str | None] = mapped_column(String(100))
    smtp_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("email_accounts.id"))
    exhibition_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("exhibitions.id", ondelete="SET NULL"), index=True
    )


class MarketingWorkspaceMember(Base):
    __tablename__ = "email_marketing_workspace_members"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class MarketingTemplate(UUIDPk, Timestamps, Base):
    __tablename__ = "email_marketing_templates"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_workspaces.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(160))
    subject: Mapped[str] = mapped_column(String(300))
    subjects: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)


class MarketingGroup(UUIDPk, Timestamps, Base):
    __tablename__ = "email_marketing_groups"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_marketing_workspaces.id"))
    name: Mapped[str] = mapped_column(String(160))


class MarketingLead(UUIDPk, Timestamps, Base):
    __tablename__ = "email_marketing_leads"
    __table_args__ = (UniqueConstraint("workspace_id", "email"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_marketing_workspaces.id"))
    email: Mapped[str] = mapped_column(String(320))
    name: Mapped[str] = mapped_column(String(160))
    opted_in: Mapped[bool] = mapped_column(Boolean)
    unsubscribe_token: Mapped[uuid.UUID] = mapped_column(default=uuid.uuid4, unique=True)
    unsubscribed: Mapped[bool] = mapped_column(Boolean, default=False)
    # A hard bounce: the address does not exist, so later campaigns skip it.
    bounced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketingGroupMember(Base):
    __tablename__ = "email_marketing_group_members"

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_groups.id"), primary_key=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_leads.id"), primary_key=True, index=True
    )


class MarketingCampaign(UUIDPk, Timestamps, Base):
    __tablename__ = "email_marketing_campaigns"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_workspaces.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(160))
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_marketing_templates.id"))
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_marketing_groups.id"))
    subject: Mapped[str] = mapped_column(String(300))
    subjects: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("email_accounts.id"))


class MarketingRecipient(Base):
    """One lead in one campaign, with what came back: opens and clicks seen through the
    tracking links, and a bounce read from the SMTP account's mailbox."""

    __tablename__ = "email_marketing_recipients"
    __table_args__ = (
        CheckConstraint("bounce_type IS NULL OR bounce_type IN ('HARD', 'SOFT')", "bounce_type"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_campaigns.id"), primary_key=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_leads.id"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_jobs.id"), unique=True)
    # In the open pixel and click links; unguessable, unlike the time-ordered ids.
    track_token: Mapped[uuid.UUID] = mapped_column(
        unique=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    open_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    clicked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    click_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bounced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bounce_type: Mapped[str | None] = mapped_column(String(4))  # HARD or SOFT
    bounce_detail: Mapped[str | None] = mapped_column(String(300))


class MarketingBlockedAddress(Base):
    __tablename__ = "email_marketing_blocked_addresses"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("email_marketing_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str] = mapped_column(String(320), primary_key=True)
    blocked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
