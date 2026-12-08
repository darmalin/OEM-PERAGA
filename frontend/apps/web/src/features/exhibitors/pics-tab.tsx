import { api, ApiError, call, type Schemas } from "@ems/api";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { PencilLine, Plus, Star, Trash2 } from "lucide-react";
import { useState } from "react";

import { can, useMe } from "@/lib/auth";
import { notifyError, notifySuccess } from "@/lib/notify";
import { Button } from "@/ui/button";
import { Field, FieldGrid } from "@/ui/field";
import { Input, Select } from "@/ui/input";
import { PanelHeader } from "@/ui/page";
import { ErrorState, TableSkeleton } from "@/ui/states";

import type { ExhibitorLead } from "./queries";

export type Pic = Schemas["ContactOut"];

export const leadPicsQuery = (leadId: string) =>
  queryOptions({
    queryKey: ["exhibitor-lead", leadId, "pics"],
    queryFn: () => call(api.GET("/api/v1/exhibitor-leads/{lead_id}/contacts", { params: { path: { lead_id: leadId } } })),
  });

interface PicValues {
  salutation: "" | "Mr." | "Ms.";
  name: string;
  email: string;
  phone: string;
  job_title: string;
}

const empty: PicValues = { salutation: "", name: "", email: "", phone: "", job_title: "" };

const toBody = (v: PicValues) => ({
  salutation: v.salutation || null,
  name: v.name.trim(),
  email: v.email.trim() || null,
  phone: v.phone.trim() || null,
  job_title: v.job_title.trim() || null,
});

const fullName = (p: Pic) => [p.salutation, p.name].filter(Boolean).join(" ");

/**
 * Everyone the sales team talks to at the company (owner request 2026-12-07). The main PIC is
 * the lead's own contact, edited on Details; it is the one the portal, quotations, and emails use.
 */
export function PicsTab({ lead }: { lead: ExhibitorLead }) {
  const me = useMe();
  const queryClient = useQueryClient();
  const pics = useQuery(leadPicsQuery(lead.id));
  const canWrite = can(me, "exhibitor_lead.update");
  const [editing, setEditing] = useState<string | null>(null); // a PIC id, or "new"
  const [busy, setBusy] = useState<string | null>(null);

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["exhibitor-lead", lead.id] });
  };

  const makeMain = async (p: Pic) => {
    if (!p.id) return;
    setBusy(p.id);
    try {
      await call(api.POST("/api/v1/exhibitor-contacts/{contact_id}/make-primary", { params: { path: { contact_id: p.id }, query: { version: p.version } } }));
      await refresh();
      notifySuccess(`${p.name} is now the main PIC`);
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(null);
    }
  };

  const remove = async (p: Pic) => {
    if (!p.id || !window.confirm(`Remove ${p.name} from the PICs?`)) return;
    setBusy(p.id);
    try {
      await call(api.DELETE("/api/v1/exhibitor-contacts/{contact_id}", { params: { path: { contact_id: p.id }, query: { version: p.version } } }));
      await refresh();
      notifySuccess(`${p.name} removed`);
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <section>
      <PanelHeader
        title="PICs"
        actions={canWrite && editing !== "new" ? <Button size="sm" variant="primary" onClick={() => setEditing("new")}><Plus aria-hidden />Add PIC</Button> : null}
      />
      {pics.isPending ? (
        <TableSkeleton rows={2} label="Loading PICs" />
      ) : pics.isError ? (
        <ErrorState error={pics.error} onRetry={() => void pics.refetch()} />
      ) : (
        <ul className="divide-y divide-line">
          {pics.data.map((p) =>
            p.id && editing === p.id ? (
              <li key={p.id} className="px-5 py-4">
                <PicForm leadId={lead.id} pic={p} onDone={() => { setEditing(null); void refresh(); }} />
              </li>
            ) : (
              <li key={p.id ?? "main"} className="flex flex-wrap items-start gap-3 px-5 py-4">
                <div className="min-w-0 flex-1 text-[13px]">
                  <p className="text-[14px] font-medium">
                    {fullName(p)}
                    {p.is_primary ? <span className="ml-2 rounded-[6px] bg-[var(--green-bg)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--green-fg)]">Main PIC</span> : null}
                  </p>
                  {p.job_title ? <p className="text-label">{p.job_title}</p> : null}
                  <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-muted">
                    {p.email ? <a href={`mailto:${p.email}`} className="hover:underline">{p.email}</a> : null}
                    {p.phone ? <a href={`tel:${p.phone}`} className="tabular hover:underline">{p.phone}</a> : null}
                  </p>
                  {p.is_primary ? <p className="mt-1 text-[12px] text-label">Edited on Details. The portal, quotations, and emails use the main PIC.</p> : null}
                </div>
                {canWrite && p.id ? (
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" disabled={!p.email} loading={busy === p.id} title={p.email ? undefined : "The main PIC needs an email."} onClick={() => void makeMain(p)}><Star aria-hidden />Make Main</Button>
                    <Button size="sm" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p.id)}><PencilLine aria-hidden /></Button>
                    <Button size="sm" variant="ghost" aria-label={`Remove ${p.name}`} onClick={() => void remove(p)}><Trash2 aria-hidden /></Button>
                  </div>
                ) : null}
              </li>
            ),
          )}
          {editing === "new" ? (
            <li className="px-5 py-4">
              <PicForm leadId={lead.id} onDone={() => { setEditing(null); void refresh(); }} />
            </li>
          ) : null}
        </ul>
      )}
    </section>
  );
}

function PicForm({ leadId, pic, onDone }: { leadId: string; pic?: Pic; onDone: () => void }) {
  const [v, setV] = useState<PicValues>(() =>
    pic ? { salutation: (pic.salutation ?? "") as PicValues["salutation"], name: pic.name, email: pic.email ?? "", phone: pic.phone ?? "", job_title: pic.job_title ?? "" } : empty,
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof PicValues>(k: K, value: PicValues[K]) => setV((s) => ({ ...s, [k]: value }));

  const save = async () => {
    if (!v.name.trim()) {
      setErrors({ name: "Enter the PIC's name." });
      return;
    }
    setBusy(true);
    try {
      if (pic?.id) {
        await call(api.PUT("/api/v1/exhibitor-contacts/{contact_id}", { params: { path: { contact_id: pic.id } }, body: { ...toBody(v), version: pic.version } }));
      } else {
        await call(api.POST("/api/v1/exhibitor-leads/{lead_id}/contacts", { params: { path: { lead_id: leadId } }, body: toBody(v) }));
      }
      notifySuccess(pic ? "PIC saved" : "PIC added");
      onDone();
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fields);
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <FieldGrid>
        <Field label="Mr./Ms.">
          {(p) => (
            <Select {...p} value={v.salutation} onChange={(e) => set("salutation", e.target.value as PicValues["salutation"])}>
              <option value="">Not set</option>
              <option value="Mr.">Mr.</option>
              <option value="Ms.">Ms.</option>
            </Select>
          )}
        </Field>
        <Field label="Name" required error={errors.name}>{(p) => <Input {...p} value={v.name} maxLength={200} onChange={(e) => set("name", e.target.value)} />}</Field>
        <Field label="Job Title" error={errors.job_title}>{(p) => <Input {...p} value={v.job_title} maxLength={200} onChange={(e) => set("job_title", e.target.value)} />}</Field>
        <Field label="Phone" error={errors.phone}>{(p) => <Input {...p} type="tel" value={v.phone} maxLength={50} onChange={(e) => set("phone", e.target.value)} />}</Field>
        <Field label="Email" error={errors.email}>{(p) => <Input {...p} type="email" value={v.email} maxLength={320} onChange={(e) => set("email", e.target.value)} />}</Field>
      </FieldGrid>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone}>Cancel</Button>
        <Button variant="primary" loading={busy} onClick={() => void save()}>{pic ? "Save PIC" : "Add PIC"}</Button>
      </div>
    </div>
  );
}
