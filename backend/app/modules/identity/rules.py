"""Pure identity rules: permission catalog, baseline roles, password policy."""

from enum import StrEnum


class ScopeType(StrEnum):
    EDITION = "EDITION"
    TEAM = "TEAM"
    OWNED = "OWNED"
    GATE = "GATE"


# spec 9.1
PERMISSIONS: dict[str, str] = {
    "exhibition.read": "View exhibitions",
    "exhibition.manage": "Create and edit exhibitions",
    "edition.read": "View editions",
    "edition.manage": "Create and edit editions",
    "visitor.read": "View visitor leads",
    "visitor.create": "Create visitor leads",
    "visitor.update": "Edit visitor leads",
    "visitor.import": "Import visitor leads from Excel",
    "visitor.export": "Export visitor leads",
    "visitor.assign": "Assign leads to agents",
    "visitor.verify": "Edit visitor verification",
    "telemarketing.call": "Log call attempts",
    "telemarketing.followup": "Manage follow-ups",
    "telemarketing.view_team": "View the team's telemarketing queue",
    "telemarketing.reassign": "Reassign leads that already have an owner",
    "registration.create": "Register visitors",
    "registration.read": "View registrations",
    "registration.resend_qr": "Resend or revoke QR credentials",
    "gate.scan": "Scan QR codes at a gate",
    "gate.view_history": "View scan history",
    "gate.manage_devices": "Manage gates and scanner devices",
    "gate.override": "Override a gate scan result",
    "report.view": "View reports and dashboard",
    "report.export": "Export reports",
    "user.manage": "Manage users, teams, and role assignments",
    "role.manage": "Edit role permissions",
    "audit_log.read": "Read the audit log",
    "email_account.manage": "Manage email sending accounts",
    "email_log.read": "View the email log",
    "email_marketing.access": "Access Email Marketing",
    "email_marketing.workspace.read": "View assigned email marketing workspaces",
    "email_marketing.workspace.manage": "Create and manage email marketing workspaces",
    "campaign.view": "View campaign links and the campaign dashboard",
    "exhibitor_lead.read": "View exhibitor leads",
    "exhibitor_lead.create": "Create exhibitor leads",
    "exhibitor_lead.update": "Edit exhibitor leads and move their sales stage",
    "booth.manage": "Create and edit the booths of an edition",
    "exhibitor.invite": "Convert exhibitor leads and issue portal invitation links",
    "exhibitor_payment.record": "Record exhibitor payments and attach proof",
    "exhibitor_payment.verify": "Verify or reject recorded exhibitor payments",
    "order_form.manage": "Set up the exhibitor order forms and their catalog",
    "exhibitor_order.review": "Approve, return, or cancel exhibitor orders and price extra items",
}

# Modules a server can switch off with EMS_DISABLED_MODULES: nobody holds their permissions there,
# so their menus, pages, and API are gone while the code and data stay (owner request
# 2026-11-27: production gets Email Marketing before the exhibitor features).
MODULE_PERMISSIONS: dict[str, frozenset[str]] = {
    "exhibitors": frozenset(
        p
        for p in PERMISSIONS
        if p.startswith(("exhibitor_", "exhibitor.", "order_form.")) or p == "booth.manage"
    ),
    "email_marketing": frozenset(p for p in PERMISSIONS if p.startswith("email_marketing.")),
}


def disabled_permissions(modules: str) -> frozenset[str]:
    """Permissions of the comma-separated module names; an unknown name is an error, so a typo
    never leaves a module on by mistake."""
    names = [m.strip() for m in modules.split(",") if m.strip()]
    unknown = [m for m in names if m not in MODULE_PERMISSIONS]
    if unknown:
        raise ValueError(f"Unknown module in EMS_DISABLED_MODULES: {', '.join(unknown)}")
    return frozenset().union(*(MODULE_PERMISSIONS[m] for m in names))


_TM_MANAGER = [
    "exhibition.read",
    "edition.read",
    "visitor.read",
    "visitor.create",
    "visitor.update",
    "visitor.import",
    "visitor.export",
    "visitor.assign",
    "visitor.verify",
    "telemarketing.call",
    "telemarketing.followup",
    "telemarketing.view_team",
    "telemarketing.reassign",
    "registration.create",
    "registration.read",
    "registration.resend_qr",
    "report.view",
    "report.export",
    "campaign.view",
]

BASELINE_ROLES: dict[str, tuple[str, list[str]]] = {
    "SUPER_ADMIN": ("Super Admin", list(PERMISSIONS)),
    "EXHIBITION_ADMIN": (
        "Exhibition Admin",
        [
            p
            for p in PERMISSIONS
            if not p.startswith("email_marketing.")
            and p not in ("exhibition.manage", "role.manage", "email_account.manage")
        ],
    ),
    "TELEMARKETING_MANAGER": ("Telemarketing Manager", _TM_MANAGER),
    "TELEMARKETING_AGENT": (
        "Telemarketing Agent",
        [
            "exhibition.read",
            "edition.read",
            "visitor.read",
            "visitor.update",
            "visitor.verify",
            "telemarketing.call",
            "telemarketing.followup",
            "registration.create",
            "registration.read",
        ],
    ),
    "GATE_SUPERVISOR": (
        "Gate Supervisor",
        [
            "exhibition.read",
            "edition.read",
            "registration.read",
            "gate.scan",
            "gate.view_history",
            "gate.manage_devices",
            "gate.override",
            "report.view",
        ],
    ),
    "GATE_STAFF": ("Gate Staff", ["edition.read", "gate.scan"]),
}

# Default display order of the baseline roles, highest access first. Custom roles get 100.
BASELINE_ROLE_ORDER: dict[str, int] = {
    "SUPER_ADMIN": 1,
    "EXHIBITION_ADMIN": 2,
    "TELEMARKETING_MANAGER": 3,
    "TELEMARKETING_AGENT": 4,
    "GATE_SUPERVISOR": 5,
    "GATE_STAFF": 6,
}

_COMMON_PASSWORDS = frozenset(
    {
        # 8 to 11 characters: allowed lengths since the minimum became 8.
        "password",
        "password1",
        "password12",
        "password123",
        "12345678",
        "123456789",
        "1234567890",
        "87654321",
        "qwerty12",
        "qwerty123",
        "qwertyuiop",
        "iloveyou",
        "iloveyou1",
        "sunshine",
        "princess",
        "football",
        "baseball",
        "welcome1",
        "welcome123",
        "admin123",
        "admin1234",
        "abc12345",
        "abcd1234",
        "letmein1",
        "changeme",
        "p@ssw0rd",
        "passw0rd",
        "11111111",
        "00000000",
        # 12 and longer
        "password1234",
        "123456789012",
        "qwertyuiop12",
        "passwordpassword",
        "iloveyou1234",
        "admin1234567",
        "welcome12345",
        "changeme1234",
        "letmein12345",
        "password123!",
        "p@ssw0rd1234",
        "qwerty123456",
        "abc123456789",
    }
)


def password_problems(password: str, min_length: int) -> list[str]:
    """Return human-readable policy violations; empty means acceptable."""
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"Must be at least {min_length} characters.")
    if password.lower() in _COMMON_PASSWORDS or len(set(password)) < 4:
        problems.append("Password is too common.")
    return problems


def normalize_email(email: str) -> str:
    return email.strip().lower()
