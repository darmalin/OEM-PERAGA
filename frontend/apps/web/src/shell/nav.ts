import {
  Archive,
  AtSign,
  Inbox,
  BarChart3,
  Building2,
  ClipboardList,
  ClipboardPen,
  Contact,
  CopyPlus,
  DoorOpen,
  FileDown,
  FileUp,
  FileText,
  Handshake,
  Gauge,
  HeartPulse,
  KeyRound,
  LayoutGrid,
  LayoutDashboard,
  ListChecks,
  Mail,
  MapPin,
  PackageCheck,
  Megaphone,
  ScanLine,
  ScrollText,
  Settings2,
  ShieldCheck,
  Smartphone,
  Signpost,
  Tags,
  TrendingUp,
  UserCog,
  Users,
  type LucideIcon,
} from "lucide-react";

import { can, canGlobal, type Me } from "@/lib/auth";

export interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  /** Any one of these permissions shows the item (the backend still checks). */
  perms: string[];
  /** Platform page: the permission must be held across every edition (Super Admin). */
  global?: boolean;
}

export interface NavGroup {
  label: string;
  /** Shown on the group's row; items inside a group show none (owner request 2026-12-01). */
  icon?: LucideIcon;
  items: NavItem[];
  globalPermission?: string;
}

export interface PanelDef {
  id: "app" | "system";
  label: string;
  home: string;
  groups: NavGroup[];
}

// Icons are relevant to their page and drawn from one set, 16px / 1.5 stroke (DESIGN.md).
export const PANELS: PanelDef[] = [
  {
    id: "app",
    label: "Admin",
    home: "/app",
    groups: [
      {
        label: "",
        items: [
          { label: "Overview", to: "/app", icon: LayoutDashboard, perms: ["report.view", "visitor.read", "gate.view_history", "exhibitor_lead.read"] },
        ],
      },
      {
        label: "Visitors",
        icon: Users,
        items: [
          { label: "Visitor Leads", to: "/app/visitor-leads", icon: Users, perms: ["visitor.read"] },
          { label: "Imports", to: "/app/imports", icon: FileUp, perms: ["visitor.import"] },
          { label: "Exports", to: "/app/exports", icon: FileDown, perms: ["visitor.export", "report.export"] },
        ],
      },
      {
        label: "Exhibitors",
        icon: Handshake,
        items: [
          { label: "Exhibitor Leads", to: "/app/exhibitor-leads", icon: Handshake, perms: ["exhibitor_lead.read"] },
          { label: "Booths", to: "/app/booths", icon: LayoutGrid, perms: ["booth.manage", "exhibitor_lead.read"] },
          { label: "Orders", to: "/app/exhibitor-orders", icon: PackageCheck, perms: ["exhibitor_lead.read"] },
          { label: "Quotation Settings", to: "/app/quotation-settings", icon: FileText, perms: ["booth.manage"] },
        ],
      },
      {
        // Won and Lost leads, and copying an edition's leads (owner request 2026-11-26),
        // in their own group (owner request 2026-11-27), with Order Forms (owner request 2026-12-06).
        label: "Exhibitor User",
        icon: Archive,
        items: [
          { label: "Closed Leads", to: "/app/exhibitor-leads/closed", icon: Archive, perms: ["exhibitor_lead.read"] },
          { label: "PIC Exhibitor", to: "/app/exhibitor-contacts", icon: Contact, perms: ["exhibitor_lead.read"] },
          { label: "Copy Leads", to: "/app/exhibitor-leads/copy", icon: CopyPlus, perms: ["exhibitor_lead.create"] },
          { label: "Order Forms", to: "/app/order-forms", icon: ClipboardPen, perms: ["order_form.manage"] },
        ],
      },
      {
        label: "Marketing",
        icon: Megaphone,
        items: [
          { label: "Form", to: "/app/campaigns", icon: Megaphone, perms: ["campaign.view"] },
          { label: "Form Dashboard", to: "/app/campaign-dashboard", icon: TrendingUp, perms: ["campaign.view"] },
        ],
      },
      {
        label: "Email Marketing",
        icon: Mail,
        globalPermission: "email_marketing.access",
        items: [
          { label: "Email Templates", to: "/app/email-marketing/templates", icon: Mail, perms: ["email_marketing.workspace.read"], global: true },
          { label: "Email Marketing Leads", to: "/app/email-marketing/leads", icon: Users, perms: ["email_marketing.workspace.read"], global: true },
          { label: "Campaigns", to: "/app/email-marketing/campaigns", icon: Megaphone, perms: ["email_marketing.workspace.read"], global: true },
          { label: "Reporting", to: "/app/email-marketing/reporting", icon: BarChart3, perms: ["email_marketing.workspace.read"], global: true },
          { label: "Setup", to: "/app/email-marketing/setup", icon: Settings2, perms: ["email_marketing.workspace.read"], global: true },
        ],
      },
      {
        label: "Gate",
        icon: DoorOpen,
        items: [
          { label: "Gates", to: "/app/gates", icon: DoorOpen, perms: ["gate.manage_devices", "gate.view_history"] },
          { label: "Devices", to: "/app/devices", icon: Smartphone, perms: ["gate.manage_devices"] },
          { label: "Scan History", to: "/app/scans", icon: ScanLine, perms: ["gate.view_history"] },
          { label: "Reconciliation", to: "/app/reconciliation", icon: ListChecks, perms: ["gate.view_history"] },
        ],
      },
      {
        label: "Insights",
        icon: BarChart3,
        items: [
          { label: "Dashboard", to: "/app/dashboard", icon: Gauge, perms: ["report.view"] },
          { label: "Reports", to: "/app/reports", icon: BarChart3, perms: ["report.view"] },
        ],
      },
      {
        label: "Setup",
        icon: Settings2,
        items: [
          { label: "Exhibitions", to: "/app/exhibitions", icon: Building2, perms: ["exhibition.read"] },
          { label: "Editions", to: "/app/editions", icon: ClipboardList, perms: ["edition.read"] },
          { label: "Venues", to: "/app/venues", icon: MapPin, perms: ["exhibition.read", "edition.manage"] },
          { label: "Custom Fields", to: "/app/custom-fields", icon: Settings2, perms: ["edition.manage"] },
          { label: "Field Options", to: "/app/field-options", icon: Tags, perms: ["edition.manage"] },
          { label: "Sources", to: "/app/lead-sources", icon: Signpost, perms: ["exhibition.read", "edition.manage"] },
        ],
      },
    ],
  },
  {
    id: "system",
    label: "System",
    home: "/system",
    groups: [
      {
        label: "",
        items: [
          { label: "Health", to: "/system", icon: HeartPulse, perms: ["user.manage", "role.manage"], global: true },
        ],
      },
      {
        label: "Access",
        icon: ShieldCheck,
        items: [
          { label: "Users", to: "/system/users", icon: UserCog, perms: ["user.manage"] },
          { label: "Roles", to: "/system/roles", icon: ShieldCheck, perms: ["user.manage", "role.manage"] },
          { label: "Teams", to: "/system/teams", icon: KeyRound, perms: ["user.manage"] },
        ],
      },
      {
        label: "Records",
        icon: ScrollText,
        items: [
          { label: "Audit Log", to: "/system/audit-log", icon: ScrollText, perms: ["audit_log.read"] },
        ],
      },
      {
        label: "Email",
        icon: AtSign,
        items: [
          { label: "Email Accounts", to: "/system/email-accounts", icon: AtSign, perms: ["email_account.manage"], global: true },
          { label: "Email Templates", to: "/system/email-templates", icon: Mail, perms: ["edition.manage"] },
          { label: "Email Log", to: "/system/email-log", icon: Inbox, perms: ["email_log.read", "email_account.manage"] },
        ],
      },
    ],
  },
];

export function visiblePanels(me: Me): PanelDef[] {
  return PANELS.map((p) => {
    const groups = p.groups
      .filter((g) => !g.globalPermission || canGlobal(me, g.globalPermission))
      .map((g) => ({ ...g, items: g.items.filter((i) => (i.global ? canGlobal(me, ...i.perms) : can(me, ...i.perms))) }))
      .filter((g) => g.items.length > 0);
    const items = groups.flatMap((g) => g.items);
    // The panel opens on its home page, or on its first visible item when home is hidden.
    const home = items.some((i) => i.to === p.home) ? p.home : (items[0]?.to ?? p.home);
    return { ...p, home, groups };
  }).filter((p) => p.groups.length > 0);
}
