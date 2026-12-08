/** Display labels for API enum values. Never render the raw codes (FRONTEND_RULES). */
const LABELS: Record<string, Record<string, string>> = {
  telemarketing_status: {
    NEW: "New",
    ANSWER: "Answer",
    NO_ANSWER: "No Answer",
    RECONTACTED: "Recontacted",
    RETRY_NO_ANSWER: "Retry No Answer",
  },
  registration_status: {
    NOT_REGISTERED: "Not Registered",
    REGISTERED: "Registered",
    CANCELLED: "Cancelled",
  },
  qr_status: { NONE: "No QR", ACTIVE: "QR Active", REVOKED: "QR Revoked" },
  attend: {
    ATTEND: "Attend",
    ATTEND_SOURCING: "Attend Sourcing",
    UNDER_CONSIDERATION: "Under Consideration",
    NOT_ATTEND: "Not Attend",
    HANG_UP_IMMEDIATELY: "Hang Up Immediately",
  },
  buyer_type: { B_SIDE: "B-Side", C_SIDE: "C-Side" },
  gender: { MALE: "Male", FEMALE: "Female", OTHER: "Other" },
  source: {
    EXCEL: "Excel",
    API: "API",
    MANUAL: "Manual",
    WEBSITE: "Website",
    TELEMARKETING: "Telemarketing",
    CAMPAIGN: "Campaign Link",
  },
  channel: {
    WEBSITE: "Website",
    ADMIN: "Admin",
    TELEMARKETING: "Telemarketing",
    API: "API",
    IMPORT: "Import",
    CAMPAIGN: "Campaign Link",
  },
  campaign_state: {
    OPEN: "Open",
    INACTIVE: "Inactive",
    NOT_STARTED: "Not Started",
    ENDED: "Ended",
    FULL: "Full",
    EDITION_CLOSED: "Edition Closed",
  },
  email_kind: {
    QR_CONFIRMATION: "QR Confirmation",
    PASSWORD_RESET: "Password Reset",
    FOLLOWUP_REMINDER: "Follow-up Reminder",
    MARKETING_CAMPAIGN: "Marketing Campaign",
    TEST: "Test",
  },
  smtp_security: {
    STARTTLS: "STARTTLS (port 587)",
    SSL: "SSL/TLS (port 465)",
    NONE: "None",
  },
  email_status: {
    QUEUED: "Queued",
    SENDING: "Sending",
    SENT: "Sent",
    FAILED: "Failed",
    CANCELLED: "Cancelled",
  },
  call_result: {
    ANSWER: "Answer",
    NO_ANSWER: "No Answer",
    BUSY: "Busy",
    INVALID_NUMBER: "Invalid Number",
  },
  scan_result: {
    FIRST_ENTRY: "First Entry",
    REPEAT_ENTRY: "Repeat Entry",
    REJECTED_UNKNOWN: "Unknown Code",
    REJECTED_REVOKED: "QR Revoked",
    REJECTED_WRONG_EDITION: "Other Edition",
    REJECTED_CANCELLED: "Registration Cancelled",
  },
  scan_mode: { ONLINE: "Online", OFFLINE: "Offline", OVERRIDE: "Override" },
  device_status: { PENDING: "Pending Activation", ACTIVE: "Active", REVOKED: "Revoked" },
  job_status: {
    QUEUED: "Queued",
    RUNNING: "Running",
    COMPLETED: "Completed",
    COMPLETED_WITH_ERRORS: "Completed With Errors",
    FAILED: "Failed",
    EXPIRED: "Expired",
  },
  edition_status: { DRAFT: "Draft", ACTIVE: "Active", CLOSED: "Closed", ARCHIVED: "Archived" },
  followup_status: { OPEN: "Open", DONE: "Done", CANCELLED: "Cancelled" },
  validity: { VALID: "Valid", INVALID: "Invalid", UNDECIDED: "Undecided" },
  scope_type: { EDITION: "Edition", TEAM: "Team", OWNED: "Own Leads", GATE: "Gate" },
  field_type: {
    text: "Text",
    textarea: "Long Text",
    number: "Number",
    date: "Date",
    select: "Select",
    multi_select: "Multi Select",
    checkbox: "Checkbox",
  },
  sales_stage: { LEAD: "Lead", OPPORTUNITY: "Opportunity", EXHIBITOR: "Exhibitor", WON: "Won", LOST: "Lost" },
  contract_status: { DRAFT: "Draft", SIGNED: "Signed" },
  quotation_status: { ISSUED: "Issued", SUPERSEDED: "Superseded", ACCEPTED: "Accepted", CANCELLED: "Cancelled" },
  stand_type: {
    RAW: "Raw Space", SHELL: "Shell Scheme",
    RAW_ONE_SIDE: "Raw Space One Side Open", RAW_TWO_SIDE: "Raw Space Two Side Open",
    RAW_THREE_SIDE: "Raw Space Three Side Open", RAW_ISLAND: "Raw Space Island",
    SHELL_ONE_SIDE: "Shell Scheme One Side Open", SHELL_TWO_SIDE: "Shell Scheme Two Side Open",
    SHELL_THREE_SIDE: "Shell Scheme Three Side Open", SHELL_ISLAND: "Shell Scheme Island",
  },
  payment_status: { PENDING: "Pending", VERIFIED: "Verified", REJECTED: "Rejected" },
  payment_method: { BANK_TRANSFER: "Bank Transfer", CASH: "Cash", OTHER: "Other" },
  payment_state: { UNPAID: "Unpaid", PARTIAL: "Partially Paid", PAID: "Paid" },
  option_field: {
    BUSINESS_TYPE: "Business Type",
    BRANCH: "Branch",
    // Retired 2026-10-22: Exhibition Type is now the lead's edition. Kept to label old rows.
    EXHIBITION_TYPE: "Exhibition Type (old)",
    // Retired 2026-10-22: Product Categories Interested In is free text. Kept to label old rows.
    PRODUCT_CATEGORY: "Product Category (old)",
  },
};

export type LabelGroup = keyof typeof LABELS;

export function label(group: LabelGroup, value: string | null | undefined): string {
  if (value == null) return "";
  return LABELS[group]?.[value] ?? value.replaceAll("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function options(group: LabelGroup): { value: string; label: string }[] {
  return Object.entries(LABELS[group] ?? {}).map(([value, l]) => ({ value, label: l }));
}
