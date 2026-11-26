import { api, call, type Schemas } from "@ems/api";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { Copy } from "lucide-react";
import { useState } from "react";
import { z } from "zod";

import { type ExhibitorLead, STAGES } from "@/features/exhibitors/queries";
import { can, useMe } from "@/lib/auth";
import { useEdition } from "@/lib/edition";
import { formatDate } from "@/lib/format";
import { options } from "@/lib/labels";
import { notifyError, notifySuccess } from "@/lib/notify";
import { Button } from "@/ui/button";
import { FilterBar, SearchFilter, SelectFilter } from "@/ui/filters";
import { Indicator } from "@/ui/indicator";
import { ListBody } from "@/ui/list";
import { Page, PageHead, Panel } from "@/ui/page";
import { EmptyState, NoAccess, NoEdition } from "@/ui/states";
import { type Column, ListTable } from "@/ui/table";

const search = z.object({
  from: z.string().optional(),
  q: z.string().optional(),
  // Exhibitors by default; "ALL" for every stage.
  stage: z.enum([...STAGES, "ALL"]).default("EXHIBITOR"),
  page: z.number().int().min(1).default(1),
  page_size: z.number().int().default(50),
});
type Search = z.infer<typeof search>;

export const Route = createFileRoute("/app/exhibitors/copy")({ validateSearch: search, component: CopyExhibitors });

const BACK = { to: "/app/exhibitors", label: "Exhibitors" };

const columns: Column<ExhibitorLead>[] = [
  {
    key: "company",
    header: "Company",
    cell: (l) => (
      <span className="flex flex-col leading-tight">
        <span>{l.company_name}</span>
        <span className="text-[12px] font-normal text-label">{l.contact_name}</span>
      </span>
    ),
  },
  { key: "stage", header: "Stage", cell: (l) => <Indicator value={l.stage} group="sales_stage" /> },
  { key: "booth", header: "Booth", hideBelow: "md", cell: (l) => <span className="tabular">{l.booth_code ?? ""}</span> },
  { key: "contact", header: "Contact", hideBelow: "lg", cell: (l) => <span className="text-muted">{l.email}</span> },
  { key: "owner", header: "Lead Owner", hideBelow: "xl", cell: (l) => l.lead_owner_name ?? <span className="text-label">Unassigned</span> },
];

/** Copy companies of another edition into the chosen one as new leads (owner request 2026-11-26). */
function CopyExhibitors() {
  const me = useMe();
  const { edition, editions } = useEdition();
  const s = Route.useSearch();
  const navigate = useNavigate({ from: Route.fullPath });
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [result, setResult] = useState<Schemas["LeadCopyOut"] | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<Search>) => {
    if ("from" in patch) setSelected(new Set());
    void navigate({ search: (prev) => ({ ...prev, page: 1, ...patch }), replace: true });
  };
  const sources = editions.filter((e) => e.id !== edition?.id).sort((a, b) => b.start_date.localeCompare(a.start_date));
  const source = sources.find((e) => e.id === s.from);
  const query = useQuery({
    queryKey: ["exhibitor-leads", source?.id, "copy", s],
    enabled: Boolean(source),
    placeholderData: keepPreviousData,
    queryFn: () =>
      call(
        api.GET("/api/v1/exhibitor-leads", {
          params: { query: { edition_id: source!.id, q: s.q, stage: s.stage === "ALL" ? undefined : [s.stage], page: s.page, page_size: s.page_size, sort: "company_name" } },
        }),
      ),
  });

  if (!edition) return <Page><NoEdition /></Page>;
  if (!can(me, "exhibitor_lead.create")) return <Page><PageHead title="Copy Exhibitors" back={BACK} /><NoAccess /></Page>;
  const items = query.data?.items ?? [];

  const copy = async () => {
    if (!source) return;
    setBusy(true);
    try {
      const out = await call(api.POST("/api/v1/exhibitor-leads/copy", { body: { source_edition_id: source.id, edition_id: edition.id, lead_ids: [...selected] } }));
      setResult(out);
      setSelected(new Set());
      void queryClient.invalidateQueries({ queryKey: ["exhibitor-leads"] });
      notifySuccess(`${out.copied} copied to ${edition.code}`, out.skipped.length ? `${out.skipped.length} skipped` : undefined);
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page>
      <PageHead
        edition
        title="Copy Exhibitors"
        back={BACK}
        meta={`Into ${edition.code} as new leads. Only the company and contact are copied: booth, quotations, contract, payments, and orders stay in the old edition.`}
      />
      {result ? (
        <Panel className="mb-4 px-4 py-3 text-[13px]">
          <p>
            <span className="font-medium">{result.copied} copied</span> to {edition.code} as Lead.{" "}
            <Link to="/app/exhibitor-leads" className="text-primary hover:underline">Open Exhibitor Leads</Link>
          </p>
          {result.skipped.length ? (
            <div className="mt-2 text-muted">
              <p>{result.skipped.length} skipped:</p>
              <ul className="mt-1 list-disc pl-5">
                {result.skipped.map((x) => <li key={x.lead_id}>{x.company_name} ({x.email}): {x.reason}</li>)}
              </ul>
            </div>
          ) : null}
        </Panel>
      ) : null}
      <Panel>
        <FilterBar>
          <SelectFilter
            className="min-w-[220px]"
            label="From Edition"
            allLabel="Choose an edition"
            value={s.from}
            onChange={(from) => set({ from })}
            options={sources.map((e) => ({ value: e.id, label: `${e.code} · ${formatDate(e.start_date)}` }))}
          />
          <SelectFilter label="Stage" allLabel="All stages" value={s.stage === "ALL" ? undefined : s.stage} onChange={(v) => set({ stage: (v ?? "ALL") as Search["stage"] })} options={options("sales_stage")} />
          <SearchFilter value={s.q} onChange={(q) => set({ q })} placeholder="Search company, contact or email" />
        </FilterBar>
        {selected.size > 0 && source ? (
          <div className="flex flex-wrap items-center gap-3 border-b border-line bg-subtle px-4 py-2 text-[13px]" role="region" aria-label="Bulk actions">
            <span className="font-medium tabular">{selected.size} selected</span>
            <Button size="sm" variant="primary" loading={busy} onClick={() => void copy()}>
              <Copy aria-hidden />
              Copy to {edition.code}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Clear Selection</Button>
          </div>
        ) : null}
        {!source ? (
          <EmptyState title={sources.length ? "Choose the edition to copy from." : "There is no other edition to copy from."} />
        ) : (
          <ListBody
            query={query}
            onPage={(page) => set({ page })}
            onPageSize={(page_size) => set({ page_size })}
            empty={<EmptyState title={`Nothing to copy in ${source.code} with these filters.`} />}
          >
            {() => (
              <ListTable
                caption={`Leads of ${source.code}`}
                rows={items}
                columns={columns}
                rowKey={(l) => l.id}
                selected={selected}
                onToggle={(id) =>
                  setSelected((prev) => {
                    const next = new Set(prev);
                    if (next.has(id)) next.delete(id);
                    else next.add(id);
                    return next;
                  })
                }
                onToggleAll={(checked) =>
                  setSelected((prev) => {
                    const next = new Set(prev);
                    items.forEach((l) => (checked ? next.add(l.id) : next.delete(l.id)));
                    return next;
                  })
                }
              />
            )}
          </ListBody>
        )}
      </Panel>
    </Page>
  );
}
