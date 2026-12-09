import { api, ApiError, call, type Schemas } from "@ems/api";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { type QuotationSettings, quotationSettingsQuery } from "@/features/quotations/queries";
import { STANDS, standLabel } from "@/features/quotations/stands";
import { can, useMe } from "@/lib/auth";
import { useEdition } from "@/lib/edition";
import { notifyError, notifySuccess } from "@/lib/notify";
import { Button } from "@/ui/button";
import { Field, FieldGrid, Section } from "@/ui/field";
import { Input, Textarea } from "@/ui/input";
import { FormActions, Page, PageHead, Panel } from "@/ui/page";
import { ErrorState, FormSkeleton, NoAccess, NoEdition } from "@/ui/states";

export const Route = createFileRoute("/app/quotation-settings/")({ component: QuotationSettingsPage });

/** The rate grid: one rate per currency and stand type; an empty box means "no rate". */
const CURRENCIES = ["IDR", "USD"] as const;
const RATE_CELLS = CURRENCIES.flatMap((cur) => STANDS.map((stand) => [cur, stand] as const));
const NUMBER = /^\d+(\.\d{1,2})?$/;
// The Application and Contract Form's wording, used when a box is left empty.
const DEFAULT_RAW_INCLUDES = "Floor space, listing in show directory and visitor invitation flyers.";
const DEFAULT_SHELL_INCLUDES = "Wall panels, fascia with company's name, lighting, power point, carpet, lockable cabinet, chairs, round table, wastepaper basket, listing in directory, visitor invitation flyers and booth cleaning.";

interface Values {
  code: string;
  company_code: string;
  start_number: string;
  place: string;
  letter_name: string;
  event_text: string;
  rates: Record<string, string>;
  raw_includes: string;
  shell_includes: string;
  raw_min_sqm: string;
  shell_min_sqm: string;
  discount_label: string;
  vat_rate: string;
  vat_base_num: string;
  vat_base_den: string;
  pph_rate: string;
  terms: TermRow[];
  schedules: { starts_on: string; terms: TermRow[] }[];
}

interface TermRow {
  label: string;
  percent: string;
  due_on: string;
}

const termRows = (terms: { label: string; percent: string; due_on?: string | null }[]): TermRow[] =>
  terms.map((t) => ({ label: t.label, percent: String(Number(t.percent)), due_on: t.due_on ?? "" }));

function termError(terms: TermRow[]): string | null {
  const total = terms.reduce((s, t) => s + Number(t.percent || 0), 0);
  if (terms.some((t) => !t.label.trim() || !NUMBER.test(t.percent))) return "Each term needs a name and a percentage.";
  if (Math.round(total * 100) !== 10000) return `The terms add up to ${total}%, not 100%.`;
  return null;
}

const termBody = (terms: TermRow[]) => terms.map((t) => ({ label: t.label.trim(), percent: t.percent, due_on: t.due_on || null }));

function toValues(s: QuotationSettings): Values {
  return {
    code: s.code ?? "",
    company_code: s.company_code,
    start_number: String(s.start_number),
    place: s.place,
    letter_name: s.letter_name ?? "",
    event_text: s.event_text ?? "",
    rates: Object.fromEntries(s.rates.map((r) => [`${r.currency}:${r.stand_type}`, String(Number(r.rate))])),
    raw_includes: s.raw_includes ?? "",
    shell_includes: s.shell_includes ?? "",
    raw_min_sqm: String(Number(s.raw_min_sqm)),
    shell_min_sqm: String(Number(s.shell_min_sqm)),
    discount_label: s.discount_label,
    vat_rate: String(Number(s.vat_rate)),
    vat_base_num: String(s.vat_base_num),
    vat_base_den: String(s.vat_base_den),
    pph_rate: String(Number(s.pph_rate)),
    terms: termRows(s.terms),
    schedules: s.term_schedules.map((x) => ({ starts_on: x.starts_on, terms: termRows(x.terms) })),
  };
}

function QuotationSettingsPage() {
  const me = useMe();
  const { edition } = useEdition();
  const q = useQuery({ ...quotationSettingsQuery(edition?.id ?? ""), enabled: Boolean(edition) });
  if (!edition) return <Page><NoEdition /></Page>;
  if (!can(me, "booth.manage")) return <Page><NoAccess /></Page>;
  return (
    <Page className="max-w-[1000px]">
      <PageHead edition title="Quotation Settings" meta={`What every quotation of ${edition.code} starts from. Quotations already made keep what they printed.`} />
      {q.isPending ? <Panel><FormSkeleton /></Panel> : q.isError ? <Panel><ErrorState error={q.error} onRetry={() => void q.refetch()} /></Panel> : (
        <SettingsForm key={`${edition.id}-${q.data.version ?? 0}`} editionId={edition.id} settings={q.data} />
      )}
    </Page>
  );
}

function SettingsForm({ editionId, settings }: { editionId: string; settings: QuotationSettings }) {
  const queryClient = useQueryClient();
  const [v, setV] = useState<Values>(() => toValues(settings));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof Values>(k: K, value: Values[K]) => setV((s) => ({ ...s, [k]: value }));

  const save = async () => {
    const e: Record<string, string> = {};
    if (!/^[A-Za-z0-9-]{1,20}$/.test(v.code.trim())) e.code = "Letters and digits, e.g. IIT.";
    if (!/^\d+$/.test(v.start_number) || Number(v.start_number) < 1) e.start_number = "A whole number, e.g. 113.";
    for (const [cur, stand] of RATE_CELLS) {
      const x = v.rates[`${cur}:${stand}`] ?? "";
      if (x && !NUMBER.test(x)) e[`rate:${cur}:${stand}`] = "Enter a number, e.g. 4850000.";
    }
    for (const k of ["raw_min_sqm", "shell_min_sqm"] as const) {
      if (v[k] && !NUMBER.test(v[k])) e[k] = "Enter a number, e.g. 18.";
    }
    const terms = termError(v.terms);
    if (terms) e.terms = terms;
    v.schedules.forEach((x, i) => {
      const problem = !x.starts_on ? "Choose the date these terms start." : termError(x.terms);
      if (problem) e[`schedule:${i}`] = problem;
    });
    setErrors(e);
    if (Object.keys(e).length) return;
    const body: Schemas["SettingsIn"] = {
      code: v.code.trim(),
      company_code: v.company_code.trim() || "PNJS",
      start_number: Number(v.start_number),
      place: v.place.trim() || "Jakarta",
      letter_name: v.letter_name.trim() || null,
      event_text: v.event_text.trim() || null,
      rates: RATE_CELLS.filter(([cur, stand]) => v.rates[`${cur}:${stand}`]).map(([cur, stand]) => ({ currency: cur, stand_type: stand, rate: v.rates[`${cur}:${stand}`] ?? "0" })),
      raw_includes: v.raw_includes.trim() || null,
      shell_includes: v.shell_includes.trim() || null,
      raw_min_sqm: v.raw_min_sqm || "0",
      shell_min_sqm: v.shell_min_sqm || "0",
      discount_label: v.discount_label.trim() || "Special Discount",
      vat_rate: v.vat_rate || "0",
      vat_base_num: Number(v.vat_base_num),
      vat_base_den: Number(v.vat_base_den),
      pph_rate: v.pph_rate || "0",
      terms: termBody(v.terms),
      term_schedules: v.schedules.map((x) => ({ starts_on: x.starts_on, terms: termBody(x.terms) })),
      // Kept as they were: each sales person now signs their own quotations.
      signer_name: settings.signer_name,
      signer_title: settings.signer_title,
      version: settings.exists ? settings.version : null,
    };
    setBusy(true);
    try {
      const out = await call(api.PUT("/api/v1/editions/{edition_id}/quotation-settings", { params: { path: { edition_id: editionId } }, body }));
      queryClient.setQueryData(quotationSettingsQuery(editionId).queryKey, out);
      notifySuccess("Quotation settings saved", `Next number ${out.next_number ?? ""}`);
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.fields);
      notifyError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel>
      <Section title="Number">
        <FieldGrid>
          <Field label="Quotation Code" required help="The middle of the number, e.g. IIT in 113/PNJS/IIT/VII/2026. Editions with the same code share the numbers." error={errors.code}>
            {(p) => <Input {...p} value={v.code} maxLength={20} onChange={(e) => set("code", e.target.value.toUpperCase())} />}
          </Field>
          <Field label="Start From" required help={settings.next_number ? `Next quotation this year: ${settings.next_number}.` : "The first number this year, after the ones already used in Excel."} error={errors.start_number}>
            {(p) => <Input {...p} inputMode="numeric" value={v.start_number} onChange={(e) => set("start_number", e.target.value.trim())} />}
          </Field>
          <Field label="Company Code" help="PNJS: PT. Peraga Nusantara Jaya Sakti.">{(p) => <Input {...p} value={v.company_code} maxLength={20} onChange={(e) => set("company_code", e.target.value.toUpperCase())} />}</Field>
        </FieldGrid>
      </Section>
      <Section title="Letter">
        <FieldGrid>
          <Field label="Exhibition Name in the Letter" className="md:col-span-2" help="e.g. INATEX 2027 (The 23rd Indonesia International Textile Sourcing and Apparel Production Technology Expo)">
            {(p) => <Textarea {...p} rows={2} value={v.letter_name} maxLength={500} onChange={(e) => set("letter_name", e.target.value)} />}
          </Field>
          <Field label="Place" help="Before the date: “Jakarta, July 22, 2026”.">{(p) => <Input {...p} value={v.place} maxLength={100} onChange={(e) => set("place", e.target.value)} />}</Field>
          <Field label="When and Where" className="md:col-span-2" help="After “which will be held on”, e.g. 14-17 April 2027 at JIEXPO Kemayoran.">
            {(p) => <Input {...p} value={v.event_text} maxLength={500} onChange={(e) => set("event_text", e.target.value)} />}
          </Field>
        </FieldGrid>
      </Section>
      <Section title="Rates per sqm">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px] text-[13px]">
            <caption className="sr-only">Rate per sqm by stand type and currency</caption>
            <thead>
              <tr className="text-left text-label">
                <th scope="col" className="pb-2 pr-3 font-normal">Stand</th>
                {CURRENCIES.map((cur) => <th key={cur} scope="col" className="pb-2 pr-3 font-normal">{cur}</th>)}
              </tr>
            </thead>
            <tbody>
              {STANDS.map((stand) => (
                <tr key={stand}>
                  <th scope="row" className="py-1 pr-3 text-left font-normal">{standLabel(stand)}</th>
                  {CURRENCIES.map((cur) => {
                    const key = `${cur}:${stand}`;
                    return (
                      <td key={cur} className="py-1 pr-3 align-top">
                        <Input aria-label={`${standLabel(stand)} (${cur})`} inputMode="decimal" value={v.rates[key] ?? ""} onChange={(e) => set("rates", { ...v.rates, [key]: e.target.value.trim() })} />
                        {errors[`rate:${key}`] ? <p className="mt-1 text-[12px] text-required">{errors[`rate:${key}`]}</p> : null}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[12px] text-label">An empty box: no quotation of that stand in that currency. A percent discount is a share of the raw space rate with the same open sides.</p>
        <FieldGrid className="mt-4">
          <Field label="Raw Space Includes" className="md:col-span-2 lg:col-span-3" help="Printed under the raw space cost.">
            {(p) => <Textarea {...p} rows={2} value={v.raw_includes} placeholder={DEFAULT_RAW_INCLUDES} maxLength={1000} onChange={(e) => set("raw_includes", e.target.value)} />}
          </Field>
          <Field label="Shell Scheme Includes" className="md:col-span-2 lg:col-span-3" help="Printed under the shell scheme cost.">
            {(p) => <Textarea {...p} rows={2} value={v.shell_includes} placeholder={DEFAULT_SHELL_INCLUDES} maxLength={1000} onChange={(e) => set("shell_includes", e.target.value)} />}
          </Field>
          <Field label="Smallest Raw Space (sqm)" help="0: any size." error={errors.raw_min_sqm}>
            {(p) => <Input {...p} inputMode="decimal" value={v.raw_min_sqm} onChange={(e) => set("raw_min_sqm", e.target.value.trim())} />}
          </Field>
          <Field label="Smallest Shell Scheme (sqm)" help="0: any size." error={errors.shell_min_sqm}>
            {(p) => <Input {...p} inputMode="decimal" value={v.shell_min_sqm} onChange={(e) => set("shell_min_sqm", e.target.value.trim())} />}
          </Field>
        </FieldGrid>
      </Section>
      <Section title="Discount and Tax">
        <FieldGrid>
          <Field label="Discount Name" help="The default; each quotation can change it.">{(p) => <Input {...p} value={v.discount_label} maxLength={60} onChange={(e) => set("discount_label", e.target.value)} />}</Field>
          <Field label="VAT (%)" help="On IDR quotations; USD ones start without VAT.">{(p) => <Input {...p} inputMode="decimal" value={v.vat_rate} onChange={(e) => set("vat_rate", e.target.value.trim())} />}</Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tax Base" help="11 / 12">{(p) => <Input {...p} inputMode="numeric" value={v.vat_base_num} onChange={(e) => set("vat_base_num", e.target.value.trim())} />}</Field>
            <Field label="of">{(p) => <Input {...p} inputMode="numeric" value={v.vat_base_den} onChange={(e) => set("vat_base_den", e.target.value.trim())} />}</Field>
          </div>
          <Field label="PPh (%)" help="Withheld by the exhibitor, taken off the total. On IDR quotations; each one can turn it off." error={errors.pph_rate}>{(p) => <Input {...p} inputMode="decimal" value={v.pph_rate} onChange={(e) => set("pph_rate", e.target.value.trim())} />}</Field>
        </FieldGrid>
      </Section>
      <Section title="Terms of Payment">
        <TermsEditor title="From the start" terms={v.terms} error={errors.terms} onChange={(terms) => set("terms", terms)} />
        {v.schedules.map((x, i) => (
          <div key={i} className="mt-6 border-t border-line pt-4">
            <div className="mb-3 flex items-end gap-3">
              <Field label="Applies from" help="Quotations dated on or after this date use these terms.">
                {(p) => <Input {...p} type="date" value={x.starts_on} onChange={(e) => set("schedules", v.schedules.map((y, j) => (j === i ? { ...y, starts_on: e.target.value } : y)))} />}
              </Field>
              <Button variant="ghost" aria-label={`Remove the terms from ${x.starts_on || "this date"}`} onClick={() => set("schedules", v.schedules.filter((_, j) => j !== i))}><Trash2 aria-hidden /></Button>
            </div>
            <TermsEditor terms={x.terms} error={errors[`schedule:${i}`]} onChange={(terms) => set("schedules", v.schedules.map((y, j) => (j === i ? { ...y, terms } : y)))} />
          </div>
        ))}
        <div className="mt-4">
          <Button variant="ghost" size="sm" disabled={v.schedules.length >= 5} onClick={() => set("schedules", [...v.schedules, { starts_on: "", terms: [{ label: "", percent: "100", due_on: "" }] }])}>
            <Plus aria-hidden />Add Terms From a Date
          </Button>
          <p className="mt-1 text-[12px] text-label">E.g. 80% and 20% for applications after 1 November, 100% after 1 February.</p>
        </div>
      </Section>
      <Section title="Signed By">
        <p className="text-[13px] text-muted">
          Each sales person signs their own quotations with the name, title, and signature in{" "}
          <Link to="/app/my-signature" className="font-medium underline">My Signature</Link>.
        </p>
      </Section>
      <FormActions>
        <Button variant="primary" loading={busy} onClick={() => void save()}>Save Settings</Button>
      </FormActions>
    </Panel>
  );
}

function TermsEditor({ title, terms, error, onChange }: { title?: string; terms: TermRow[]; error?: string; onChange: (terms: TermRow[]) => void }) {
  const change = (i: number, patch: Partial<TermRow>) => onChange(terms.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <div className="flex flex-col gap-3">
      {title ? <p className="text-[13px] font-medium">{title}</p> : null}
      {terms.map((t, i) => (
        <div key={i} className="grid grid-cols-[minmax(0,1fr)_96px_160px_auto] items-end gap-3 max-sm:grid-cols-2">
          <Field label={`Term ${i + 1}`}>{(p) => <Input {...p} value={t.label} maxLength={60} onChange={(e) => change(i, { label: e.target.value })} />}</Field>
          <Field label="%">{(p) => <Input {...p} inputMode="decimal" value={t.percent} onChange={(e) => change(i, { percent: e.target.value.trim() })} />}</Field>
          <Field label="Date">{(p) => <Input {...p} type="date" value={t.due_on} onChange={(e) => change(i, { due_on: e.target.value })} />}</Field>
          <Button variant="ghost" aria-label={`Remove term ${i + 1}`} disabled={terms.length === 1} onClick={() => onChange(terms.filter((_, j) => j !== i))}><Trash2 aria-hidden /></Button>
        </div>
      ))}
      {error ? <p className="text-[12px] text-required">{error}</p> : null}
      <div><Button variant="ghost" size="sm" disabled={terms.length >= 10} onClick={() => onChange([...terms, { label: "", percent: "", due_on: "" }])}><Plus aria-hidden />Add Term</Button></div>
    </div>
  );
}
