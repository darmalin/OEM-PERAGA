import { api, call, type Schemas } from "@ems/api";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { z } from "zod";

import { useEdition } from "@/lib/edition";
import { Button } from "@/ui/button";
import { FilterBar, SearchFilter } from "@/ui/filters";
import { Indicator } from "@/ui/indicator";
import { ListBody } from "@/ui/list";
import { Page, PageHead, Panel } from "@/ui/page";
import { EmptyState, NoEdition } from "@/ui/states";
import { type Column, ListTable } from "@/ui/table";

type PicRow = Schemas["ContactRowOut"];

const search = z.object({
  q: z.string().optional(),
  page: z.number().int().min(1).default(1),
  page_size: z.number().int().default(20),
});
type Search = z.infer<typeof search>;

export const Route = createFileRoute("/app/exhibitor-contacts/")({ validateSearch: search, component: ExhibitorPics });

const columns: Column<PicRow>[] = [
  {
    key: "name",
    header: "PIC",
    cell: (p) => (
      <span className="flex flex-col leading-tight">
        <span>
          {[p.salutation, p.name].filter(Boolean).join(" ")}
          {p.is_primary ? <span className="ml-2 text-[11px] font-medium text-[var(--green-fg)]">Main</span> : null}
        </span>
        <span className="text-[12px] font-normal text-label">{p.job_title ?? ""}</span>
      </span>
    ),
  },
  { key: "company", header: "Company", cell: (p) => p.company_name },
  { key: "phone", header: "Phone", hideBelow: "lg", cell: (p) => <span className="tabular">{p.phone ?? ""}</span> },
  { key: "email", header: "Email", hideBelow: "md", cell: (p) => <span className="break-all">{p.email ?? ""}</span> },
  { key: "stage", header: "Stage", hideBelow: "xl", cell: (p) => <Indicator value={p.stage} group="sales_stage" /> },
];

/** Every PIC of the edition's exhibitor leads in one list (owner request 2026-12-07). */
function ExhibitorPics() {
  const { edition } = useEdition();
  const s = Route.useSearch();
  const navigate = useNavigate({ from: Route.fullPath });
  const set = (patch: Partial<Search>) => void navigate({ search: (prev) => ({ ...prev, page: 1, ...patch }), replace: true });
  const query = useQuery({
    queryKey: ["exhibitor-contacts", edition?.id, s],
    enabled: Boolean(edition),
    placeholderData: keepPreviousData,
    queryFn: () => call(api.GET("/api/v1/exhibitor-contacts", { params: { query: { edition_id: edition!.id, q: s.q, page: s.page, page_size: s.page_size } } })),
  });

  if (!edition) return <Page><NoEdition /></Page>;
  const clear = () => void navigate({ search: { page: 1, page_size: s.page_size }, replace: true });

  return (
    <Page>
      <PageHead edition title="PIC Exhibitor" meta={query.data ? `${query.data.total.toLocaleString("en")} PICs in ${edition.code}${s.q ? " matching the search" : ""}` : edition.code} />
      <Panel>
        <FilterBar active={Boolean(s.q)} onClear={clear}>
          <SearchFilter value={s.q} onChange={(q) => set({ q })} placeholder="Search name, company, email or phone" />
        </FilterBar>
        <ListBody
          query={query}
          onPage={(page) => set({ page })}
          onPageSize={(page_size) => set({ page_size })}
          empty={
            s.q ? (
              <EmptyState title="No PIC matches the search." action={<Button onClick={clear}>Clear Search</Button>} />
            ) : (
              <EmptyState title={`No exhibitor leads in ${edition.code} yet.`} />
            )
          }
        >
          {(rows) => (
            <ListTable
              caption="PICs of the exhibitor leads"
              rows={rows}
              columns={columns}
              rowKey={(p) => p.id ?? `main-${p.exhibitor_lead_id}`}
              rowLink={(p) => ({ to: "/app/exhibitor-leads/$leadId", params: { leadId: p.exhibitor_lead_id }, search: { tab: "pics" } })}
            />
          )}
        </ListBody>
      </Panel>
    </Page>
  );
}
