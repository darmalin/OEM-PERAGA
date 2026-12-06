import { api, call, type Schemas } from "@ems/api";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { formatDateTime } from "@/lib/format";
import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Input, Select } from "@/ui/input";
import { FormActions, Panel, PanelHeader } from "@/ui/page";
import { EmptyState, ErrorState, TableSkeleton } from "@/ui/states";

import { BlockedEmails } from "./blocked-emails";
import { LeadFiles } from "./lead-files";
import { ActionError, params } from "./shared";
import { templatesQuery } from "./templates";

const leadsPath = "/api/v1/email-marketing/workspaces/{workspace_id}/leads";
const groupsPath = "/api/v1/email-marketing/workspaces/{workspace_id}/groups";
const campaignsPath = "/api/v1/email-marketing/workspaces/{workspace_id}/campaigns";
const leadKey = (id: string) => ["email-marketing", id, "leads"];
const groupKey = (id: string) => ["email-marketing", id, "groups"];
const campaignKey = (id: string) => ["email-marketing", id, "campaigns"];

type Lead = Schemas["MarketingLeadOut"];
type Group = Schemas["GroupOut"];
type Campaign = Schemas["CampaignOut"];

export function Leads({ id, manage }: { id: string; manage: boolean }) {
  const cache = useQueryClient();
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Lead | "new" | null>(null);
  const query = useQuery({
    queryKey: [...leadKey(id), page],
    queryFn: () => call(api.GET(leadsPath, { params: { ...params(id), query: { page } } })),
  });
  const group = useMutation({
    mutationFn: (name: string) => call(api.POST(groupsPath, { params: params(id), body: { name } })),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: groupKey(id) });
      await cache.invalidateQueries({ queryKey: leadKey(id) });
    },
  });
  if (query.isPending) return <Panel><TableSkeleton rows={3} /></Panel>;
  if (query.isError) return <Panel><ErrorState error={query.error} onRetry={() => void query.refetch()} /></Panel>;
  const { items, groups, total } = query.data;
  const names = new Map(groups.map((item) => [item.id, item.name]));
  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader title="Contact groups" />
        <div className="space-y-4 p-5">
          {groups.length ? (
            <ul className="flex flex-wrap gap-2">
              {groups.map((item) => (
                <li key={item.id} className="rounded-md border border-line px-3 py-1.5 text-sm">{item.name} · {item.count}</li>
              ))}
            </ul>
          ) : <p className="text-sm text-muted">No contact groups yet.</p>}
          {manage && (
            <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              group.mutate(String(new FormData(form).get("name")), { onSuccess: () => form.reset() });
            }}>
              <Field label="New group name">{(p) => <Input {...p} required name="name" maxLength={160} />}</Field>
              <Button type="submit" variant="secondary" disabled={group.isPending}>Add group</Button>
            </form>
          )}
          <ActionError error={group.error} />
        </div>
      </Panel>
      <LeadFiles id={id} groups={groups} manage={manage} refreshed={async () => {
        setPage(1);
        await Promise.all([cache.invalidateQueries({ queryKey: leadKey(id) }), cache.invalidateQueries({ queryKey: groupKey(id) })]);
      }} />
      {editing && <LeadForm id={id} groups={groups} key={editing === "new" ? "new" : editing.id}
        lead={editing === "new" ? undefined : editing} close={() => setEditing(null)} />}
      <Panel>
        <PanelHeader title={`Contacts (${total.toLocaleString()})`} actions={manage && <Button onClick={() => setEditing("new")}>Add lead</Button>} />
        {items.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-muted"><tr>{["Name", "Email", "Groups", "Consent", ...(manage ? ["Actions"] : [])].map((title) => (
                <th key={title} scope="col" className="px-4 py-3 font-medium">{title}</th>
              ))}</tr></thead>
              <tbody className="divide-y divide-line">
                {items.map((item) => (
                  <tr key={item.id} className="border-t border-line">
                    <td className="px-4 py-3 font-medium">{item.name}</td>
                    <td className="px-4 py-3">{item.email}</td>
                    <td className="px-4 py-3">{item.group_ids?.map((key) => names.get(key)).join(", ") || "—"}</td>
                    <td className="px-4 py-3">{item.unsubscribed ? "Unsubscribed" : item.opted_in ? "Subscribed" : "No consent"}</td>
                    {manage && <td className="px-4 py-3"><Button variant="secondary" onClick={() => setEditing(item)} aria-label={`Edit ${item.name}`}>Edit</Button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No contacts on this page." />}
        {total > 50 && (
          <FormActions>
            <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <span className="text-sm text-muted">Page {page}</span>
            <Button variant="secondary" disabled={page * 50 >= total} onClick={() => setPage(page + 1)}>Next</Button>
          </FormActions>
        )}
      </Panel>
    </div>
  );
}

function LeadForm({ id, lead, groups, close }: { id: string; lead?: Lead; groups: Group[]; close: () => void }) {
  const cache = useQueryClient();
  const save = useMutation({
    mutationFn: (body: Schemas["LeadCreate"]) => lead
      ? call(api.PUT("/api/v1/email-marketing/workspaces/{workspace_id}/leads/{lead_id}", {
        params: { path: { workspace_id: id, lead_id: lead.id } },
        body: { name: body.name, opted_in: body.opted_in, group_ids: body.group_ids },
      }))
      : call(api.POST(leadsPath, { params: params(id), body })),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: leadKey(id) });
      await cache.invalidateQueries({ queryKey: groupKey(id) });
      close();
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    save.mutate({
      name: String(fields.get("name")),
      email: lead?.email ?? String(fields.get("email")),
      opted_in: fields.has("consent") && !lead?.unsubscribed,
      group_ids: fields.getAll("group").map(String),
    });
  }
  return (
    <Panel>
      <PanelHeader title={lead ? "Edit lead" : "Add lead"} />
      <form onSubmit={submit}>
        <fieldset disabled={save.isPending} className="grid gap-4 p-5 md:grid-cols-2">
          <Field label="Full name" required>{(p) => <Input {...p} name="name" defaultValue={lead?.name} required maxLength={160} />}</Field>
          <Field label="Email address" required>{(p) => <Input {...p} type="email" name="email" defaultValue={lead?.email} readOnly={Boolean(lead)} required />}</Field>
          <label className="flex items-center gap-2 text-sm md:col-span-2">
            <input name="consent" type="checkbox" disabled={lead?.unsubscribed} defaultChecked={lead?.opted_in ?? false} />
            {lead?.unsubscribed ? "This contact unsubscribed." : "This contact agreed to receive marketing emails."}
          </label>
          {groups.length > 0 && (
            <fieldset className="space-y-2 md:col-span-2">
              <legend className="mb-1 text-sm font-medium">Groups</legend>
              {groups.map((item) => (
                <label key={item.id} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" name="group" value={item.id} defaultChecked={lead?.group_ids?.includes(item.id)} />
                  {item.name}
                </label>
              ))}
            </fieldset>
          )}
          <ActionError error={save.error} />
        </fieldset>
        <FormActions>
          <Button type="button" variant="secondary" disabled={save.isPending} onClick={close}>Cancel</Button>
          <Button type="submit" disabled={save.isPending}>Save lead</Button>
        </FormActions>
      </form>
    </Panel>
  );
}

function useCampaigns(id: string) {
  return useQuery({
    queryKey: campaignKey(id),
    queryFn: () => call(api.GET(campaignsPath, { params: params(id) })),
    refetchInterval: (query) => query.state.data?.some((campaign) => campaign.pending > 0) ? 5000 : false,
  });
}

function Progress({ campaign }: { campaign: Campaign }) {
  const percent = campaign.total ? Math.floor(campaign.sent * 100 / campaign.total) : 0;
  return (
    <div className="min-w-0 space-y-1 text-sm">
      <div className="font-medium">{campaign.status}</div>
      {campaign.total > 0 && (
        <>
          <progress className="h-2 w-40 max-w-full accent-blue-600" max={100} value={percent} aria-label="Sent percentage" />
          <div className="text-muted">{campaign.sent} of {campaign.total} sent ({percent}%)</div>
        </>
      )}
    </div>
  );
}

export function Campaigns({ id, manage }: { id: string; manage: boolean }) {
  const cache = useQueryClient();
  const query = useCampaigns(id);
  const [adding, setAdding] = useState(false);
  const [confirm, setConfirm] = useState<Campaign | null>(null);
  const send = useMutation({
    mutationFn: (campaign_id: string) => call(api.POST("/api/v1/email-marketing/workspaces/{workspace_id}/campaigns/{campaign_id}/send", {
      params: { path: { workspace_id: id, campaign_id } },
    })),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: campaignKey(id) });
      await cache.invalidateQueries({ queryKey: ["email-marketing", id, "report"] });
      setConfirm(null);
    },
  });
  return (
    <div className="space-y-4">
      {adding && <CampaignForm id={id} close={() => setAdding(false)} />}
      {confirm && (
        <Panel>
          <PanelHeader title={`Send ${confirm.name}?`} />
          <div className="space-y-3 p-5">
            <p className="text-sm text-muted">EMS will queue this email for subscribed contacts in the selected group using the workspace SMTP account.</p>
            <ActionError error={send.error} />
          </div>
          <FormActions>
            <Button variant="secondary" disabled={send.isPending} onClick={() => setConfirm(null)}>Cancel</Button>
            <Button disabled={send.isPending} onClick={() => send.mutate(confirm.id)}>{send.isPending ? "Queuing…" : "Queue send"}</Button>
          </FormActions>
        </Panel>
      )}
      <Panel>
        <PanelHeader title="Campaigns" actions={manage && <Button onClick={() => setAdding(true)}>New campaign</Button>} />
        {query.isPending ? <TableSkeleton rows={3} /> : query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> :
          query.data.length ? (
            <ul className="divide-y divide-line">
              {query.data.map((campaign) => (
                <li key={campaign.id} className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-[minmax(0,1fr)_14rem_auto]">
                  <div><div className="font-medium">{campaign.name}</div><div className="text-sm text-muted">{campaign.subject}</div></div>
                  <Progress campaign={campaign} />
                  <span>{manage && campaign.status === "Draft" && <Button variant="secondary" onClick={() => { send.reset(); setConfirm(campaign); }}>Send</Button>}</span>
                </li>
              ))}
            </ul>
          ) : <EmptyState title="No campaigns yet." />}
      </Panel>
    </div>
  );
}

function CampaignForm({ id, close }: { id: string; close: () => void }) {
  const cache = useQueryClient();
  const templates = useQuery(templatesQuery(id));
  const groups = useQuery({
    queryKey: groupKey(id),
    queryFn: () => call(api.GET(groupsPath, { params: params(id) })),
  });
  const save = useMutation({
    mutationFn: (body: Schemas["CampaignIn"]) => call(api.POST(campaignsPath, { params: params(id), body })),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: campaignKey(id) });
      close();
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    save.mutate({ name: String(fields.get("name")), template_id: String(fields.get("template")), group_id: String(fields.get("group")) });
  }
  const ready = Boolean(templates.data?.length && groups.data?.length);
  return (
    <Panel>
      <PanelHeader title="New campaign draft" />
      <form onSubmit={submit}>
        <fieldset disabled={save.isPending} className="grid gap-4 p-5 md:grid-cols-3">
          <Field label="Campaign name" required>{(p) => <Input {...p} name="name" required maxLength={160} />}</Field>
          <Field label="Email template" required>{(p) => (
            <Select {...p} name="template" defaultValue="" required>
              <option value="" disabled>Choose a template</option>
              {templates.data?.map((template) => <option key={template.id} value={template.id}>{template.name}</option>)}
            </Select>
          )}</Field>
          <Field label="Recipient group" required>{(p) => (
            <Select {...p} name="group" defaultValue="" required>
              <option value="" disabled>Choose a group</option>
              {groups.data?.map((item) => <option key={item.id} value={item.id}>{item.name} ({item.count})</option>)}
            </Select>
          )}</Field>
          {templates.isSuccess && groups.isSuccess && !ready && <p className="text-sm text-muted md:col-span-3">Add an email template and a contact group to create a campaign.</p>}
          <ActionError error={save.error ?? templates.error ?? groups.error} />
        </fieldset>
        <FormActions>
          <Button type="button" variant="secondary" onClick={close} disabled={save.isPending}>Cancel</Button>
          <Button type="submit" disabled={!ready || save.isPending}>Create draft</Button>
        </FormActions>
      </form>
    </Panel>
  );
}

export function Reporting({ id, manage }: { id: string; manage: boolean }) {
  return <div className="space-y-4"><PeriodSummary id={id} /><CampaignReporting id={id} /><BlockedEmails id={id} manage={manage} /></div>;
}

function CampaignReporting({ id }: { id: string }) {
  const campaigns = useCampaigns(id);
  const [idSelected, setSelected] = useState("");
  const selected = idSelected || campaigns.data?.[0]?.id || "";
  const report = useQuery({
    queryKey: ["email-marketing", id, "report", selected],
    queryFn: () => call(api.GET("/api/v1/email-marketing/workspaces/{workspace_id}/campaigns/{campaign_id}/report", {
      params: { path: { workspace_id: id, campaign_id: selected } },
    })),
    enabled: Boolean(selected),
    refetchInterval: (query) => query.state.data?.campaign.pending ? 5000 : false,
  });
  if (campaigns.isPending) return <Panel><TableSkeleton rows={3} /></Panel>;
  if (campaigns.isError) return <Panel><ErrorState error={campaigns.error} onRetry={() => void campaigns.refetch()} /></Panel>;
  if (!selected) return <Panel><EmptyState title="Create a campaign to see a report here." /></Panel>;
  return (
    <Panel>
      <PanelHeader title="Campaign delivery report" />
      <div className="space-y-4 p-5">
        <Field label="Campaign" className="max-w-md">
          {(p) => (
            <Select {...p} value={selected} onChange={(event) => setSelected(event.target.value)}>
              {campaigns.data.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </Select>
          )}
        </Field>
        {report.isPending ? <TableSkeleton rows={3} /> : report.isError ? <ErrorState error={report.error} onRetry={() => void report.refetch()} /> : (
          <>
            <Progress campaign={report.data.campaign} />
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              {([["Total", report.data.campaign.total], ["Sent", report.data.campaign.sent], ["Pending", report.data.campaign.pending],
                ["Failed", report.data.campaign.failed], ["Cancelled", report.data.campaign.cancelled],
                ["Opened", report.data.campaign.opened], ["Clicked", report.data.campaign.clicked], ["Bounced", report.data.campaign.bounced]] as const).map(([label, count]) => (
                <div key={label} className="rounded-md border border-line p-3">
                  <dt className="text-sm text-muted">{label}</dt>
                  <dd className="text-xl font-semibold">
                    {count}
                    {/* Engagement as a share of the emails that went out. */}
                    {["Opened", "Clicked", "Bounced"].includes(label) && report.data.campaign.sent + report.data.campaign.bounced > 0 ? (
                      <span className="ml-1 text-sm font-normal text-muted">{Math.round((100 * count) / (report.data.campaign.sent + report.data.campaign.bounced))}%</span>
                    ) : null}
                  </dd>
                </div>
              ))}
            </dl>
            <p className="text-sm text-muted">
              Opened is an estimate: some mail apps load images by themselves, and others block them. Clicked is exact.
              Bounces are read from the sending mailbox every 10 minutes. Spam reports are not available with cPanel email.
            </p>
            {report.data.recipients.length ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead><tr>{["Recipient", "Status", "Sent time", "Opened", "Clicked", "Bounce"].map((label) => <th key={label} scope="col" className="px-3 py-2">{label}</th>)}</tr></thead>
                  <tbody className="divide-y divide-line">
                    {report.data.recipients.map((recipient) => (
                      <tr key={recipient.email} className="border-t border-line">
                        <td className="px-3 py-2">{recipient.email}</td>
                        <td className="px-3 py-2 capitalize">{recipient.status.toLowerCase()}</td>
                        <td className="px-3 py-2">{recipient.sent_at ? formatDateTime(recipient.sent_at) : "—"}</td>
                        <td className="px-3 py-2">{recipient.opened_at ? `${formatDateTime(recipient.opened_at)} (${recipient.open_count}×)` : "—"}</td>
                        <td className="px-3 py-2">{recipient.clicked_at ? `${formatDateTime(recipient.clicked_at)} (${recipient.click_count}×)` : "—"}</td>
                        <td className="px-3 py-2" title={recipient.bounce_detail ?? undefined}>
                          {recipient.bounce_type === "HARD" ? "Hard: address not found" : recipient.bounce_type === "SOFT" ? "Soft: try again later" : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState title="This campaign has no queued recipients yet." />}
          </>
        )}
      </div>
    </Panel>
  );
}

const utcDate = (date: Date) => date.toISOString().slice(0, 10);

function PeriodSummary({ id }: { id: string }) {
  const today = utcDate(new Date());
  const [start, setStart] = useState(`${today.slice(0, 7)}-01`);
  const [end, setEnd] = useState(today);
  const report = useQuery({
    queryKey: ["email-marketing", id, "period-report", start, end],
    queryFn: () => call(api.GET("/api/v1/email-marketing/workspaces/{workspace_id}/period-report", {
      params: { ...params(id), query: { start, end } },
    })),
    enabled: Boolean(start && end && start <= end),
  });
  const data = report.data;
  const metrics = data ? [
    ["Total", data.total], ["Sent", data.sent], ["Failed", data.failed], ["Pending", data.pending],
    ["Cancelled", data.cancelled], ["Opened", data.opened], ["Total clicks", data.clicks],
  ] as const : [];
  function exportCsv() {
    const lines = [["Start (UTC)", "End (UTC)", ...metrics.map(([name]) => name)],
      [start, end, ...metrics.map(([, count]) => count)]];
    const url = URL.createObjectURL(new Blob([lines.map((row) => row.join(",")).join("\r\n")], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `email-marketing-${start}-to-${end}.csv`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <Panel>
      <PanelHeader title="Delivery by period" actions={<Button variant="secondary" disabled={!data} onClick={exportCsv}>Export CSV</Button>} />
      <div className="space-y-4 p-5">
        <div className="flex flex-wrap gap-3">
          <Field label="Start date (UTC)">{(p) => <Input {...p} type="date" value={start} onChange={(e) => setStart(e.target.value)} />}</Field>
          <Field label="End date (UTC)">{(p) => <Input {...p} type="date" value={end} onChange={(e) => setEnd(e.target.value)} />}</Field>
        </div>
        {report.isError ? <ErrorState error={report.error} onRetry={() => void report.refetch()} /> : data ? (
          <>
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
              {metrics.map(([name, count]) => <div key={name} className="rounded-md border border-line p-3"><dt className="text-sm text-muted">{name}</dt><dd className="text-xl font-semibold">{count}</dd></div>)}
            </dl>
            <p className="text-sm text-muted">Today's workspace quota (UTC) · {data.daily_remaining} remaining of {data.daily_limit} · {data.daily_used} queued</p>
            <p className="text-sm text-muted">Totals use the date emails were queued. Opened is an estimate of unique recipients. Total clicks includes repeat clicks.</p>
          </>
        ) : start && end && start <= end ? <TableSkeleton rows={2} /> : <p className="text-sm text-muted">Choose a valid date range.</p>}
      </div>
    </Panel>
  );
}
