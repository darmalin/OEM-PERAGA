import { api } from "@ems/api";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { ChevronRight, LogOut, Maximize2, Menu as MenuIcon, Minimize2, Search, Signature, X } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";

import { can, useMe } from "@/lib/auth";
import { cn } from "@/lib/cn";
import { type PageWidth, setPageWidth, usePageWidth } from "@/lib/layout";
import { Button } from "@/ui/button";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuRadioGroup, MenuRadioItem, MenuSeparator, MenuTrigger } from "@/ui/menu";

import { CommandBar } from "./command-bar";
import { type PanelDef, visiblePanels } from "./nav";

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}

function isActive(path: string, to: string, home: string): boolean {
  // A panel root (/app, /system) matches only itself; any other page also its sub-pages.
  const root = to === home && to.split("/").length <= 2;
  return root ? path === to : path === to || path.startsWith(`${to}/`);
}

const GROUPS_KEY = "ems.nav.groups";

/** Groups the person opened or closed by hand, by panel and label; kept in this browser only. */
function storedGroups(): Record<string, boolean> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "{}");
    return value && typeof value === "object" ? (value as Record<string, boolean>) : {};
  } catch {
    return {};
  }
}

export function Sidebar({ panel, panels, onNavigate }: { panel: PanelDef; panels: PanelDef[]; onNavigate?: () => void }) {
  const [choices, setChoices] = useState(storedGroups);
  const path = useRouterState({ select: (s) => s.location.pathname });
  // Existing registration detail URLs belong to the Visitor Leads workspace.
  const navigationPath = path.replace(/^\/app\/registrations(?=\/|$)/, "/app/visitor-leads/registrations");
  // The most specific item wins: /app/exhibitors/copy is Copy Exhibitors, not Exhibitors.
  const current = panel.groups
    .flatMap((g) => g.items.map((i) => i.to))
    .filter((to) => isActive(navigationPath, to, panel.home))
    .sort((a, b) => b.length - a.length)[0];
  // The group of the open page is always open; closing it lasts only until the next page.
  // Other groups stay as the person left them, closed at first (owner request 2026-11-26: the
  // menu was too long with every group open).
  const [closedHere, setClosedHere] = useState<{ label: string; page: string | undefined } | null>(null);
  const isOpen = (label: string, holdsCurrent: boolean) =>
    holdsCurrent
      ? !(closedHere?.label === label && closedHere.page === current)
      : (choices[`${panel.id}:${label}`] ?? false);
  const toggle = (label: string, open: boolean, holdsCurrent: boolean) => {
    if (holdsCurrent) {
      setClosedHere(open ? { label, page: current } : null);
      return;
    }
    setChoices((prev) => {
      const next = { ...prev, [`${panel.id}:${label}`]: !open };
      try {
        localStorage.setItem(GROUPS_KEY, JSON.stringify(next));
      } catch {
        /* storage unavailable: the choice lasts until the page reloads */
      }
      return next;
    });
  };
  return (
    <nav aria-label={`${panel.label} navigation`} className="brand-nav flex h-full flex-col gap-0.5 overflow-y-auto px-3 py-4">
      {panels.length > 1 ? (
        <div className="brand-panel-switch mb-3 grid grid-flow-col gap-1 rounded-[8px] bg-input p-1" role="group" aria-label="Panel">
          {panels.map((p) => (
            <Link
              key={p.id}
              to={p.home as "/"}
              onClick={onNavigate}
              aria-current={p.id === panel.id ? "page" : undefined}
              className={cn(
                "flex h-7 items-center justify-center rounded-[6px] text-[12px] font-medium text-label hover:text-ink pointer-coarse:h-10",
                p.id === panel.id && "bg-bg text-ink shadow-[0_1px_2px_rgb(0_0_0/0.08)]",
              )}
            >
              {p.label}
            </Link>
          ))}
        </div>
      ) : null}
      {panel.groups.map((g) => {
        const holdsCurrent = g.items.some((i) => i.to === current);
        const open = !g.label || isOpen(g.label, holdsCurrent);
        const listId = `nav-${panel.id}-${g.label.toLowerCase().replace(/\W+/g, "-")}`;
        // Menu as a tree (owner request 2026-12-01): a group is a row with its icon and a chevron,
        // its pages indented under a guide line, without icons. Ungrouped pages are rows of their own.
        return (
          <div key={g.label || "top"}>
            {g.label ? (
              <button
                type="button"
                onClick={() => toggle(g.label, open, holdsCurrent)}
                aria-expanded={open}
                aria-controls={listId}
                className="flex h-9 w-full items-center gap-2.5 rounded-[8px] px-2 text-left text-[13px] pointer-coarse:h-11"
              >
                {g.icon ? <g.icon className="size-4 shrink-0" strokeWidth={1.5} aria-hidden /> : null}
                <span className="flex-1">{g.label}</span>
                {/* A closed group still shows that the open page is inside it. */}
                {!open && holdsCurrent ? (
                  <>
                    <span className="nav-group-dot size-1.5 rounded-full bg-primary" aria-hidden />
                    <span className="sr-only">(current page)</span>
                  </>
                ) : null}
                <ChevronRight className={cn("size-4 shrink-0 transition-transform motion-reduce:transition-none", open && "rotate-90")} aria-hidden />
              </button>
            ) : null}
            {open ? (
              <ul id={listId} className={cn("flex flex-col gap-0.5", g.label && "nav-tree my-0.5 ml-[15px] border-l pl-2.5")}>
                {g.items.map((item) => {
                  const active = item.to === current;
                  return (
                    <li key={item.to}>
                      <Link
                        to={item.to as "/"}
                        // Router also sets aria-current; panel roots must not match every child page.
                        activeOptions={{ exact: item.to !== current || item.to.split("/").length <= 2, includeSearch: false }}
                        onClick={onNavigate}
                        aria-current={active ? "page" : undefined}
                        className="flex h-9 items-center gap-2.5 rounded-[8px] px-2 text-[13px] pointer-coarse:h-11"
                      >
                        {g.label ? null : <item.icon className="size-4 shrink-0" strokeWidth={1.5} aria-hidden />}
                        {item.label}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>
        );
      })}
    </nav>
  );
}

function UserMenu() {
  const me = useMe();
  const width = usePageWidth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const signOut = async () => {
    await api.POST("/api/v1/auth/logout");
    queryClient.clear();
    await navigate({ to: "/login" });
  };
  return (
    <Menu>
      <MenuTrigger asChild>
        <button
          className="grid size-8 place-items-center rounded-full bg-input text-[12px] font-semibold text-ink hover:bg-hover pointer-coarse:size-11"
          aria-label={`Account menu for ${me.user.full_name}`}
        >
          {initials(me.user.full_name)}
        </button>
      </MenuTrigger>
      <MenuContent>
        <div className="px-2 py-2">
          <p className="text-[13px] font-medium">{me.user.full_name}</p>
          <p className="text-[12px] text-label">{me.user.email}</p>
        </div>
        <MenuSeparator />
        <MenuLabel>Page Width</MenuLabel>
        <MenuRadioGroup value={width} onValueChange={(v) => setPageWidth(v as PageWidth)}>
          <MenuRadioItem value="full">
            <span className="flex items-center gap-2"><Maximize2 className="size-4 text-muted" aria-hidden />Full Width</span>
          </MenuRadioItem>
          <MenuRadioItem value="centered">
            <span className="flex items-center gap-2"><Minimize2 className="size-4 text-muted" aria-hidden />Centered</span>
          </MenuRadioItem>
        </MenuRadioGroup>
        <MenuSeparator />
        {can(me, "exhibitor_lead.update") ? (
          <MenuItem onSelect={() => void navigate({ to: "/app/my-signature" })}>
            <Signature aria-hidden />
            My Signature
          </MenuItem>
        ) : null}
        <MenuItem onSelect={() => void signOut()}>
          <LogOut aria-hidden />
          Sign Out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

export function Shell({ panelId, children }: { panelId: PanelDef["id"]; children: ReactNode }) {
  const me = useMe();
  const panels = visiblePanels(me);
  const panel = panels.find((p) => p.id === panelId);
  const [drawer, setDrawer] = useState(false);
  const [command, setCommand] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommand((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-[8px] focus:bg-bg focus:px-3 focus:py-2">
        Skip to content
      </a>
      <header className="brand-header sticky top-0 z-30 flex h-12 items-center gap-2 border-b border-line bg-bg px-3">
        <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setDrawer(true)} aria-label="Open navigation">
          <MenuIcon aria-hidden />
        </Button>
        <Link to="/" className="brand-logo" aria-label="PERAGA Expo home">
          <img src="/peraga-expo-logo.png" alt="PERAGA Expo" width={330} height={58} />
        </Link>
        <div className="flex-1" />
        <Button
          variant="secondary"
          className="w-[280px] justify-start gap-2 text-label max-md:w-auto max-md:px-2"
          onClick={() => setCommand(true)}
          aria-label="Search or go to a page (Ctrl+K)"
        >
          <Search aria-hidden />
          <span className="max-md:hidden">Search or go to</span>
          <kbd className="ml-auto rounded-[4px] border border-line px-1.5 text-[11px] text-label max-md:hidden">Ctrl K</kbd>
        </Button>
        <UserMenu />
      </header>
      <div className="flex flex-1">
        {panel ? (
          <aside className="brand-sidebar sticky top-12 h-[calc(100dvh-48px)] w-[232px] shrink-0 border-r border-line bg-subtle max-lg:hidden">
            <Sidebar panel={panel} panels={panels} />
          </aside>
        ) : null}
        <main id="main" className="min-w-0 flex-1">
          {children}
        </main>
      </div>
      {drawer && panel ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button className="absolute inset-0 bg-black/40" aria-label="Close navigation" onClick={() => setDrawer(false)} />
          <aside className="brand-sidebar absolute inset-y-0 left-0 flex w-[280px] flex-col bg-subtle shadow-overlay">
            <div className="flex h-12 items-center justify-end border-b border-line px-3">
              <Button variant="ghost" size="icon" onClick={() => setDrawer(false)} aria-label="Close navigation">
                <X aria-hidden />
              </Button>
            </div>
            <Sidebar panel={panel} panels={panels} onNavigate={() => setDrawer(false)} />
          </aside>
        </div>
      ) : null}
      <CommandBar open={command} onOpenChange={setCommand} panels={panels} />
    </div>
  );
}
