"""Imports every model so Alembic sees the full metadata."""

from app.core.audit import AuditLog
from app.core.db import Base
from app.core.idempotency import IdempotencyKey
from app.core.outbox import OutboxEvent
from app.modules.campaigns.models import CampaignLink, CampaignSubmission, CampaignView
from app.modules.checkin.models import Gate, ScanAttempt, ScannerDevice, VisitorCheckin
from app.modules.email_marketing.models import (
    MarketingBlockedAddress,
    MarketingCampaign,
    MarketingGroup,
    MarketingGroupMember,
    MarketingLead,
    MarketingRecipient,
    MarketingTemplate,
    MarketingWorkspace,
    MarketingWorkspaceMember,
)
from app.modules.exhibitions.models import Edition, EditionCounter, Exhibition, Venue
from app.modules.exhibitors.models import (
    Booth,
    ExhibitorAccount,
    ExhibitorContract,
    ExhibitorContractCounter,
    ExhibitorLead,
    ExhibitorPayment,
)
from app.modules.identity.models import (
    PasswordResetToken,
    Permission,
    Role,
    RolePermission,
    Team,
    User,
    UserRoleAssignment,
    UserTeamMembership,
)
from app.modules.importexport.models import (
    ExportJob,
    ImportJob,
    ImportMappingPreset,
    ImportRowError,
)
from app.modules.mail.models import EmailAccount, EmailJob, EmailLog
from app.modules.orders.models import (
    ExhibitorFormWaiver,
    ExhibitorOrder,
    ExhibitorOrderCounter,
    ExhibitorOrderFile,
    ExhibitorOrderLine,
    OrderForm,
    OrderFormAllowance,
    OrderFormItem,
    OrderFormOption,
)
from app.modules.quotations.models import ExhibitorQuotation, QuotationCounter, QuotationSettings
from app.modules.registrations.models import (
    EmailTemplate,
    QrCredential,
    VisitorRegistration,
)
from app.modules.telemarketing.models import (
    AssignmentJob,
    FollowupReminder,
    LeadAssignmentHistory,
    RoundRobinCursor,
    VisitorCallActivity,
    VisitorFollowup,
    VisitorFollowupChange,
    VisitorVerification,
)
from app.modules.visitors.models import (
    EditionFieldOption,
    LeadSourceOption,
    VisitorCustomFieldDefinition,
    VisitorLead,
)

__all__ = [
    "AssignmentJob",
    "AuditLog",
    "Base",
    "Booth",
    "CampaignLink",
    "CampaignSubmission",
    "CampaignView",
    "Edition",
    "EditionCounter",
    "EditionFieldOption",
    "EmailAccount",
    "EmailJob",
    "EmailLog",
    "EmailTemplate",
    "Exhibition",
    "ExhibitorAccount",
    "ExhibitorContract",
    "ExhibitorContractCounter",
    "ExhibitorFormWaiver",
    "ExhibitorLead",
    "ExhibitorOrder",
    "ExhibitorOrderCounter",
    "ExhibitorOrderFile",
    "ExhibitorOrderLine",
    "ExhibitorPayment",
    "ExhibitorQuotation",
    "ExportJob",
    "FollowupReminder",
    "Gate",
    "IdempotencyKey",
    "ImportJob",
    "ImportMappingPreset",
    "ImportRowError",
    "LeadAssignmentHistory",
    "LeadSourceOption",
    "MarketingBlockedAddress",
    "MarketingCampaign",
    "MarketingGroup",
    "MarketingGroupMember",
    "MarketingLead",
    "MarketingRecipient",
    "MarketingTemplate",
    "MarketingWorkspace",
    "MarketingWorkspaceMember",
    "OrderForm",
    "OrderFormAllowance",
    "OrderFormItem",
    "OrderFormOption",
    "OutboxEvent",
    "PasswordResetToken",
    "Permission",
    "QrCredential",
    "QuotationCounter",
    "QuotationSettings",
    "Role",
    "RolePermission",
    "RoundRobinCursor",
    "ScanAttempt",
    "ScannerDevice",
    "Team",
    "User",
    "UserRoleAssignment",
    "UserTeamMembership",
    "Venue",
    "VisitorCallActivity",
    "VisitorCheckin",
    "VisitorCustomFieldDefinition",
    "VisitorFollowup",
    "VisitorFollowupChange",
    "VisitorLead",
    "VisitorRegistration",
    "VisitorVerification",
]
