import {
  AtSign,
  Inbox,
  BarChart3,
  Building2,
  ClipboardList,
  ClipboardPen,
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
  Store,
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
        items: [
          { label: "Visitor Leads", to: "/app/visitor-leads", icon: Users, perms: ["visitor.read"] },
          { label: "Imports", to: "/app/imports", icon: FileUp, perms: ["visitor.import"] },
          { label: "Exports", to: "/app/exports", icon: FileDown, perms: ["visitor.export", "report.export"] },
        ],
      },
      {
        // Selling a booth, up to Convert.
        label: "Sales",
        items: [
          { label: "Exhibitor Leads", to: "/app/exhibitor-leads", icon: Handshake, perms: ["exhibitor_lead.read"] },
          { label: "Booths", to: "/app/booths", icon: LayoutGrid, perms: ["booth.manage", "exhibitor_lead.read"] },
          { label: "Quotation Settings", to: "/app/quotation-settings", icon: FileText, perms: ["booth.manage"] },
        ],
      },
      {
        // Converted leads and what they order (owner request 2026-11-26).
        label: "Exhibitors",
        items: [
          { label: "Exhibitors", to: "/app/exhibitors", icon: Store, perms: ["exhibitor_lead.read"] },
          { label: "Orders", to: "/app/exhibitor-orders", icon: PackageCheck, perms: ["exhibitor_lead.read"] },
          { label: "Order Forms", to: "/app/order-forms", icon: ClipboardPen, perms: ["order_form.manage"] },
          { label: "Copy Exhibitors", to: "/app/exhibitors/copy", icon: CopyPlus, perms: ["exhibitor_lead.create"] },
        ],
      },
      {
        label: "Marketing",
        items: [
          { label: "Form", to: "/app/campaigns", icon: Megaphone, perms: ["campaign.view"] },
          { label: "Form Dashboard", to: "/app/campaign-dashboard", icon: TrendingUp, perms: ["campaign.view"] },
        ],
      },
      {
        label: "Email Marketing",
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
        items: [
          { label: "Gates", to: "/app/gates", icon: DoorOpen, perms: ["gate.manage_devices", "gate.view_history"] },
          { label: "Devices", to: "/app/devices", icon: Smartphone, perms: ["gate.manage_devices"] },
          { label: "Scan History", to: "/app/scans", icon: ScanLine, perms: ["gate.view_history"] },
          { label: "Reconciliation", to: "/app/reconciliation", icon: ListChecks, perms: ["gate.view_history"] },
        ],
      },
      {
        label: "Insights",
        items: [
          { label: "Dashboard", to: "/app/dashboard", icon: Gauge, perms: ["report.view"] },
          { label: "Reports", to: "/app/reports", icon: BarChart3, perms: ["report.view"] },
        ],
      },
      {
        label: "Setup",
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
        items: [
          { label: "Users", to: "/system/users", icon: UserCog, perms: ["user.manage"] },
          { label: "Roles", to: "/system/roles", icon: ShieldCheck, perms: ["user.manage", "role.manage"] },
          { label: "Teams", to: "/system/teams", icon: KeyRound, perms: ["user.manage"] },
        ],
      },
      {
        label: "Records",
        items: [
          { label: "Audit Log", to: "/system/audit-log", icon: ScrollText, perms: ["audit_log.read"] },
        ],
      },
      {
        label: "Email",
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
