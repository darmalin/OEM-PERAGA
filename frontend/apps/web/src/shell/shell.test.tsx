import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createMemoryHistory, createRootRoute, createRoute, createRouter, RouterProvider } from "@tanstack/react-router";
import { afterEach, describe, expect, it } from "vitest";

import { PANELS } from "./nav";
import { Sidebar } from "./shell";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

async function renderAt(path: string) {
  const panel = PANELS.find((p) => path.startsWith(`/${p.id}`))!;
  const root = createRootRoute({ component: () => <Sidebar panel={panel} panels={PANELS} /> });
  const route = createRoute({ getParentRoute: () => root, path: "$" });
  const router = createRouter({ routeTree: root.addChildren([route]), history: createMemoryHistory({ initialEntries: [path] }) });
  await router.load();
  render(<RouterProvider router={router} />);
  return screen.findByRole("navigation");
}

describe("Sidebar active navigation", () => {
  it.each([
    ["/app", "Overview"],
    ["/app/visitor-leads", "Visitor Leads"],
    ["/app/visitor-leads/example", "Visitor Leads"],
    ["/app/visitor-leads/registrations", "Visitor Leads"],
    ["/app/registrations/example", "Visitor Leads"],
    ["/app/visitor-leads?search=test", "Visitor Leads"],
    ["/app/exhibitor-leads", "Exhibitor Leads"],
    ["/app/exhibitor-leads/closed", "Closed Leads"],
    ["/app/exhibitor-leads/copy", "Copy Leads"],
    ["/system", "Health"],
    ["/system/users", "Users"],
  ])("marks only the current menu at %s", async (path, label) => {
    const panel = PANELS.find((p) => path.startsWith(`/${p.id}`))!;
    const root = createRootRoute({ component: () => <Sidebar panel={panel} panels={PANELS} /> });
    const route = createRoute({ getParentRoute: () => root, path: "$" });
    const router = createRouter({
      routeTree: root.addChildren([route]),
      history: createMemoryHistory({ initialEntries: [path] }),
    });
    await router.load();
    render(<RouterProvider router={router} />);
    const nav = await screen.findByRole("navigation");
    const menuLinks = within(nav).getAllByRole("list").flatMap((list) => within(list).getAllByRole("link"));
    expect(menuLinks.filter((link) => link.getAttribute("aria-current") === "page").map((link) => link.textContent)).toEqual([label]);
  });
});

describe("Sidebar groups", () => {
  it("keeps the current page's group open, and remembers the others", async () => {
    localStorage.setItem("ems.nav.groups", JSON.stringify({ "app:Visitors": false }));
    const nav = await renderAt("/app/visitor-leads");
    const exhibitors = within(nav).getByRole("button", { name: "Exhibitors" });
    expect(within(nav).getByRole("button", { name: "Visitors" }).getAttribute("aria-expanded")).toBe("true");
    expect(exhibitors.getAttribute("aria-expanded")).toBe("false");
    expect(within(nav).queryByRole("link", { name: "Exhibitor Leads" })).toBeNull();

    fireEvent.click(exhibitors);
    expect(within(nav).getByRole("link", { name: "Exhibitor Leads" })).toBeTruthy();
    cleanup();
    const again = await renderAt("/app/visitor-leads");
    expect(within(again).getByRole("button", { name: "Exhibitors" }).getAttribute("aria-expanded")).toBe("true");
    // Closed before, but this page is in it: open.
    expect(within(again).getByRole("button", { name: "Visitors" }).getAttribute("aria-expanded")).toBe("true");
  });

  it("opens Exhibitor User, not Exhibitors, on Closed Leads", async () => {
    const nav = await renderAt("/app/exhibitor-leads/closed");
    expect(within(nav).getByRole("button", { name: "Exhibitor User" }).getAttribute("aria-expanded")).toBe("true");
    expect(within(nav).getByRole("button", { name: "Exhibitors" }).getAttribute("aria-expanded")).toBe("false");
  });
});
