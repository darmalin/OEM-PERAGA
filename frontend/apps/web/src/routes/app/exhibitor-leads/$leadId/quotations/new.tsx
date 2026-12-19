import { ApiError, api, call } from "@ems/api";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { Plus, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { z } from "zod";

import { type BoothChoice, BoothPicker } from "@/features/exhibitors/booth-picker";
import { type ExhibitorLead, exhibitorLeadQuery } from "@/features/exhibitors/queries";
import { type Quotation, type QuotationInput, type QuotationPreview, quotationQuery, quotationSettingsQuery, type QuotationSettings, quotationSignerQuery } from "@/features/quotations/queries";
import { currentStand, isShell, rawOf, type Stand, STANDS, standLabel, termsFor } from "@/features/quotations/stands";
import { QuotationSummary } from "@/features/quotations/summary";
import { formatMoney } from "@/lib/format";
import { notifyError, notifySuccess } from "@/lib/notify";
import { Button } from "@/ui/button";
import { Checkbox } from "@/ui/checkbox";
import { Field, FieldGrid, Section } from "@/ui/field";
import { Input, Select, Textarea } from "@/ui/input";
import { FormActions, Page, PageHead, Panel, PanelHeader } from "@/ui/page";
import { ErrorState, FormSkeleton } from "@/ui/states";

export const Route = createFileRoute("/app/exhibitor-leads/$leadId/quotations/new")({
  validateSearch: z.object({ replaces: z.string().optional() }),
  component: NewQuotation,
});

type Mode = "percent" | "amount";

interface TermRow {
  label: string;
  mode: Mode;
  value: string;
  due_on: string;
}

interface DiscountRow {
  label: string;
  mode: Mode;
  value: string;
}

// The first discount's names (owner request 2026-12-06); the second takes any name.
const DISCOUNT_LABELS = ["Discount", "Early Bird Discount", "Special Discount"];

interface Values {
  stand_type: Stand;
  currency: string;
  package_code: string;
  package_qty: string;
  booth: { id: string | null; code: string } | null;
  width_m: string;
  length_m: string;
  area_sqm: string;
  complimentary_sqm: string;
  stand_rate: string;
  raw_rate: string;
  discounts: DiscountRow[];
  vat: boolean;
  vat_amount: string;
  pph: boolean;
  rounded_total: string;
  terms: TermRow[];
  title: string;
  sales_note: string;
  issued_on: string;
  recipient_company: string;
  recipient_address: string;
  attention: string;
  includes: string;
  notes: string;
}

const NUMBER = /^\d+(\.\d{1,2})?$/;

function rateOf(s: QuotationSettings, currency: string, stand: string): string {
  return s.rates.find((r) => r.currency === currency && r.stand_type === stand)?.rate ?? "";
}

/** VAT is added on IDR, unless the settings say its prices already include it. */
function vatOf(s: QuotationSettings, currency: string): boolean {
  return currency === "IDR" && !s.vat_included_currencies.includes(currency);
}

function initial(s: QuotationSettings, lead: { company_name: string; contact_name: string; booth_id?: string | null; booth_code?: string | null }, from?: Quotation): Values {
  const currencies = [...new Set(s.rates.map((r) => r.currency))];
  const currency = from?.currency ?? (currencies.includes("IDR") ? "IDR" : (currencies[0] ?? "IDR"));
  const stand = from ? currentStand(from.stand_type) : "RAW_ONE_SIDE";
  return {
    stand_type: stand,
    currency,
    package_code: from?.package_code ?? "",
    package_qty: from ? String(from.package_qty) : "1",
    booth: from ? (from.booth_code ? { id: from.booth_id ?? null, code: from.booth_code } : null) : lead.booth_id && lead.booth_code ? { id: lead.booth_id, code: lead.booth_code } : null,
    width_m: from?.width_m ? String(Number(from.width_m)) : "",
    length_m: from?.length_m ? String(Number(from.length_m)) : "",
    area_sqm: from && !from.width_m ? String(Number(from.area_sqm)) : "",
    complimentary_sqm: from ? String(Number(from.complimentary_sqm)) : "0",
    stand_rate: from ? String(Number(from.stand_rate)) : rateOf(s, currency, stand),
    raw_rate: from ? String(Number(from.raw_rate)) : rateOf(s, currency, rawOf(stand)),
    discounts: from?.discounts.length
      ? from.discounts.map((d) => ({ label: d.label, mode: d.percent != null ? "percent" : "amount", value: String(Number(d.percent ?? d.amount)) }))
      : [{ label: DISCOUNT_LABELS.includes(s.discount_label) ? s.discount_label : "Special Discount", mode: "percent", value: "" }],
    vat: from ? Number(from.vat_rate) > 0 : vatOf(s, currency),
    vat_amount: from?.vat_manual ? String(Number(from.vat_amount)) : "",
    pph: from ? Number(from.pph_rate) > 0 : currency === "IDR",
    rounded_total: from?.rounded_total ? String(Number(from.rounded_total)) : "",
    terms: from
      ? from.terms.map((t) => ({ label: t.label, mode: t.fixed ? "amount" : "percent", value: String(Number(t.fixed ? t.amount : (t.share ?? t.percent))), due_on: t.due_on ?? "" }))
      : termRows(s, ""),
    title: from?.title ?? "",
    sales_note: from?.sales_note ?? "",
    issued_on: "",
    recipient_company: from?.recipient_company ?? lead.company_name,
    recipient_address: from?.recipient_address ?? "",
    attention: from?.attention ?? lead.contact_name,
    includes: from?.includes ?? "",
    notes: from?.notes ?? "",
  };
}

/** The settings' terms for a quotation date (today when empty). */
function termRows(s: QuotationSettings, date: string): TermRow[] {
  const day = date || new Date().toISOString().slice(0, 10);
  return termsFor(s, day).map((t) => ({ label: t.label, mode: "percent" as Mode, value: String(Number(t.percent)), due_on: t.due_on ?? "" }));
}

function body(v: Values, replaces?: string): QuotationInput {
  const opt = (x: string) => (x.trim() ? x.trim() : null);
  const hasSize = v.width_m && v.length_m;
  return {
    stand_type: v.stand_type,
    currency: v.currency,
    package_code: v.package_code || null,
    package_qty: Number(v.package_qty) || 1,
    booth_id: v.booth?.id ?? null,
    booth_code: v.booth && !v.booth.id ? v.booth.code : null,
    width_m: hasSize ? v.width_m : null,
    length_m: hasSize ? v.length_m : null,
    area_sqm: hasSize ? null : opt(v.area_sqm),
    complimentary_sqm: v.package_code ? "0" : v.complimentary_sqm || "0",
    stand_rate: opt(v.stand_rate),
    raw_rate: opt(v.raw_rate),
    discounts: v.discounts
      .filter((d) => d.value && Number(d.value) > 0)
      .map((d) => ({ label: d.label.trim(), ...(d.mode === "percent" ? { percent: d.value } : { amount: d.value }) })),
    vat: v.vat,
    vat_amount: v.vat ? opt(v.vat_amount) : null,
    pph: v.pph,
    rounded_total: opt(v.rounded_total),
    terms: v.terms.map((t) => ({ label: t.label.trim(), ...(t.mode === "percent" ? { percent: t.value } : { amount: t.value }), due_on: t.due_on || null })),
    title: opt(v.title),
    sales_note: opt(v.sales_note),
    issued_on: opt(v.issued_on),
    recipient_company: opt(v.recipient_company),
    recipient_address: opt(v.recipient_address),
    attention: opt(v.attention),
    includes: opt(v.includes),
    notes: opt(v.notes),
    replaces_id: replaces ?? null,
  };
}

/** Errors the browser can tell before asking the server. */
function check(v: Values): Record<string, string> {
  const e: Record<string, string> = {};
  const hasSize = v.width_m || v.length_m;
  if (v.package_code) {
    if (!/^\d+$/.test(v.package_qty) || Number(v.package_qty) < 1) e.package_qty = "A whole number, e.g. 2.";
  } else if (hasSize) {
    if (!NUMBER.test(v.width_m) || Number(v.width_m) <= 0) e.width_m = "Enter the width in metres, e.g. 6.";
    if (!NUMBER.test(v.length_m) || Number(v.length_m) <= 0) e.length_m = "Enter the length in metres, e.g. 21.";
  } else if (!v.booth?.id && (!NUMBER.test(v.area_sqm) || Number(v.area_sqm) <= 0)) {
    e.width_m = "Enter the width and length, or the area.";
  }
  for (const k of ["complimentary_sqm", "stand_rate", "raw_rate", "vat_amount", "rounded_total"] as const) {
    if (v[k] && !NUMBER.test(v[k])) e[k] = "Enter a number, e.g. 25.";
  }
  v.discounts.forEach((d, i) => {
    if (d.value && !NUMBER.test(d.value)) e[`discount_${i}`] = "Enter a number, e.g. 10.";
    else if (d.mode === "percent" && Number(d.value) > 100) e[`discount_${i}`] = "At most 100%.";
    else if (d.value && Number(d.value) > 0 && !d.label.trim()) e[`discount_${i}`] = "Give the discount a name.";
  });
  const shares = v.terms.filter((t) => t.mode === "percent");
  const total = shares.reduce((s, t) => s + Number(t.value || 0), 0);
  if (v.terms.some((t) => !t.label.trim() || !NUMBER.test(t.value) || Number(t.value) <= 0)) e.terms = "Each term needs a name and a percentage or an amount.";
  else if (shares.length && Math.round(total * 100) !== 10000) e.terms = `The percentage terms add up to ${total}%, not 100%.`;
  return e;
}

function NewQuotation() {
  const { leadId } = Route.useParams();
  const { replaces } = Route.useSearch();
  const lead = useQuery(exhibitorLeadQuery(leadId));
  const settings = useQuery({ ...quotationSettingsQuery(lead.data?.edition_id ?? ""), enabled: Boolean(lead.data) });
  const from = useQuery({ ...quotationQuery(replaces ?? ""), enabled: Boolean(replaces) });
  const back = { to: "/app/exhibitor-leads/$leadId", label: lead.data?.company_name ?? "Exhibitor lead", params: { leadId } };

  if (lead.isPending || settings.isPending || (replaces && from.isPending)) {
    return <Page><PageHead title="New Quotation" back={back} /><Panel><FormSkeleton /></Panel></Page>;
  }
  const err = lead.error ?? settings.error ?? from.error;
  if (err || !lead.data || !settings.data) {
    return <Page><PageHead title="New Quotation" back={back} /><Panel><ErrorState error={err} /></Panel></Page>;
  }
  return <QuotationForm key={replaces ?? "new"} leadId={leadId} lead={lead.data} settings={settings.data} from={replaces ? from.data : undefined} back={back} />;
}

function QuotationForm({ leadId, lead, settings, from, back }: {
  leadId: string;
  lead: ExhibitorLead;
  settings: QuotationSettings;
  from?: Quotation;
  back: { to: string; label: string; params: Record<string, string> };
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [v, setV] = useState<Values>(() => initial(settings, lead, from));
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<QuotationPreview | null>(null);
  const [serverError, setServerError] = useState<{ message: string; fields: Record<string, string> } | null>(null);
  const errors = useMemo(() => check(v), [v]);
  const set = <K extends keyof Values>(key: K, value: Values[K]) => setV((s) => ({ ...s, [key]: value }));
  const setTerm = (i: number, change: Partial<TermRow>) => {
    setTermsTouched(true);
    setV((s) => ({ ...s, terms: s.terms.map((x, j) => (j === i ? { ...x, ...change } : x)) }));
  };
  const setDiscount = (i: number, change: Partial<DiscountRow>) => setV((s) => ({ ...s, discounts: s.discounts.map((x, j) => (j === i ? { ...x, ...change } : x)) }));
  const currencies = [...new Set([...settings.rates.map((r) => r.currency), v.currency])];
  const payload = useMemo(() => JSON.stringify(body(v, from?.id)), [v, from?.id]);
  const valid = Object.keys(errors).length === 0;

  // The summary follows the form after a short pause; the server does the arithmetic.
  useEffect(() => {
    if (!valid) return;
    let live = true;
    const t = window.setTimeout(() => {
      call(api.POST("/api/v1/exhibitor-leads/{lead_id}/quotations/preview", { params: { path: { lead_id: leadId } }, body: JSON.parse(payload) as QuotationInput }))
        .then((p) => {
          if (!live) return;
          setPreview(p);
          setServerError(null);
        })
        .catch((e: unknown) => {
          if (!live) return;
          setPreview(null);
          setServerError(e instanceof ApiError ? { message: e.message, fields: e.fields } : { message: "Could not compute the summary.", fields: {} });
        });
    }, 400);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [payload, valid, leadId]);

  const changeRates = (currency: string, stand: Stand) => {
    setV((s) => {
      const pkg = s.package_code
        ? settings.packages.find((x) => x.code === s.package_code && x.currency === currency)
        : undefined;
      return {
        ...s,
        currency,
        stand_type: stand,
        package_code: pkg ? s.package_code : "",
        stand_rate: pkg ? String(Number(pkg.price)) : rateOf(settings, currency, stand),
        raw_rate: pkg ? String(Number(pkg.price)) : rateOf(settings, currency, rawOf(stand)),
        vat: currency === s.currency ? s.vat : vatOf(settings, currency),
        pph: currency === s.currency ? s.pph : currency === "IDR",
      };
    });
  };

  // The terms follow the quotation date until staff change them (30/50/20 before 1 November,
  // 80/20 after, ...).
  const [termsTouched, setTermsTouched] = useState(Boolean(from));
  const changeDate = (date: string) => setV((s) => ({ ...s, issued_on: date, terms: termsTouched ? s.terms : termRows(settings, date) }));
  const signer = useQuery(quotationSignerQuery());
  const unsigned = signer.data ? !signer.data.ready : false;

  const create = async () => {
    setBusy(true);
    try {
      const made = await call(api.POST("/api/v1/exhibitor-leads/{lead_id}/quotations", { params: { path: { lead_id: leadId } }, body: JSON.parse(payload) as QuotationInput }));
      void queryClient.invalidateQueries({ queryKey: ["exhibitor-lead", leadId, "quotations"] });
      if (from) void queryClient.invalidateQueries({ queryKey: ["quotation", from.id] });
      notifySuccess(`Quotation ${made.number} created`, formatMoney(made.total_amount, made.currency));
      await navigate({ to: "/app/exhibitor-leads/$leadId/quotations/$quotationId", params: { leadId, quotationId: made.id } });
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };

  const fieldError = (k: string) => errors[k] ?? serverError?.fields[k];
  const packageSelected = Boolean(v.package_code);
  const vatIncluded = settings.vat_included_currencies.includes(v.currency);
  const packagesHere = settings.packages.filter((x) => x.currency === v.currency);
  const choosePackage = (code: string) => {
    if (!code) {
      setV((s) => ({ ...s, package_code: "", package_qty: "1" }));
      return;
    }
    const pkg =
      settings.packages.find((x) => x.code === code && x.currency === v.currency) ??
      settings.packages.find((x) => x.code === code);
    if (!pkg) return;
    setV((s) => ({
      ...s,
      package_code: pkg.code,
      package_qty: s.package_qty || "1",
      stand_type: currentStand(pkg.stand_type),
      currency: pkg.currency,
      width_m: String(Number(pkg.width_m)),
      length_m: String(Number(pkg.length_m)),
      area_sqm: "",
      stand_rate: String(Number(pkg.price)),
      raw_rate: String(Number(pkg.price)),
      vat: vatOf(settings, pkg.currency),
      pph: pkg.currency === "IDR",
    }));
  };

  const pickBooth = (c: BoothChoice) => {
    if (c.kind === "listed") {
      setV((s) => ({ ...s, booth: { id: c.booth.id, code: c.booth.code }, area_sqm: s.width_m ? s.area_sqm : String(Number(c.booth.area_sqm)) }));
    } else {
      set("booth", { id: null, code: c.code });
    }
  };

  return (
    <Page>
      <PageHead title={from ? `Revise ${from.number}` : "New Quotation"} back={back} meta={from ? "The new quotation gets its own number; this one becomes Superseded." : `For ${lead.company_name}. Check the summary, then create it.`} />
      {unsigned ? (
        <p className="rounded-[8px] bg-[var(--amber-bg)] px-4 py-3 text-[13px] text-[var(--amber-fg)]">
          Quotations carry the signature of the person who makes them. Add yours in{" "}
          <Link to="/app/my-signature" className="font-medium underline">My Signature</Link> first.
        </p>
      ) : null}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_460px]">
        <Panel className="min-w-0">
          <Section title="Recipient">
            <FieldGrid>
              <Field label="Quotation Name" help="Printed in the Subject line, e.g. Hall A, front row.">{(p) => <Input {...p} value={v.title} maxLength={200} onChange={(e) => set("title", e.target.value)} />}</Field>
              <Field label="Company" required>{(p) => <Input {...p} value={v.recipient_company} maxLength={300} onChange={(e) => set("recipient_company", e.target.value)} />}</Field>
              <Field label="Attention" help="Printed as “Dear, …”, e.g. Ms. Novy.">{(p) => <Input {...p} value={v.attention} maxLength={200} onChange={(e) => set("attention", e.target.value)} />}</Field>
              <Field label="Address" className="md:col-span-2 lg:col-span-3" help="Up to two lines, as on the letter.">{(p) => <Textarea {...p} rows={2} value={v.recipient_address} maxLength={1000} onChange={(e) => set("recipient_address", e.target.value)} />}</Field>
            </FieldGrid>
          </Section>
          <Section title="Space">
            <FieldGrid>
              {settings.packages.length > 0 ? (
                <Field label="Package" help="A whole booth, or per sqm.">
                  {(p) => (
                    <Select {...p} value={v.package_code} onChange={(e) => choosePackage(e.target.value)}>
                      <option value="">Per sqm</option>
                      {packagesHere.map((x) => (
                        <option key={`${x.code}:${x.currency}`} value={x.code}>{x.label} ({Number(x.width_m)}x{Number(x.length_m)} m)</option>
                      ))}
                    </Select>
                  )}
                </Field>
              ) : null}
              {packageSelected ? (
                <Field label="Quantity" required help="How many packages." error={fieldError("package_qty")}>
                  {(p) => <Input {...p} inputMode="numeric" value={v.package_qty} onChange={(e) => set("package_qty", e.target.value.trim())} />}
                </Field>
              ) : null}
              <Field label="Stand" required>
                {(p) => (
                  <Select {...p} value={v.stand_type} disabled={packageSelected} onChange={(e) => changeRates(v.currency, e.target.value as Stand)}>
                    {STANDS.map((st) => <option key={st} value={st}>{standLabel(st)}</option>)}
                  </Select>
                )}
              </Field>
              <Field label="Currency" required>
                {(p) => (
                  <Select {...p} value={v.currency} onChange={(e) => changeRates(e.target.value, v.stand_type)}>
                    {currencies.map((c) => <option key={c} value={c}>{c}</option>)}
                  </Select>
                )}
              </Field>
              <Field label="Booth" help="Optional. A listed booth, or any code typed in.">
                {(p) =>
                  v.booth ? (
                    <div className="flex h-9 items-center justify-between rounded-[8px] border border-line px-3 text-[14px]">
                      <span className="tabular font-medium">{v.booth.code}{v.booth.id ? "" : " (not in the list)"}</span>
                      <Button variant="ghost" size="sm" aria-label="Remove the booth" onClick={() => set("booth", null)}><X aria-hidden /></Button>
                    </div>
                  ) : (
                    <BoothPicker editionId={lead.edition_id} canAdd onPick={pickBooth} inputId={p.id} describedBy={p["aria-describedby"]} addLabel={(code) => `Use code “${code}”`} placeholder="Search or type a booth code" />
                  )
                }
              </Field>
              {packageSelected ? (
                <Field label="Size" help="From the package and the quantity.">
                  {(p) => <Input {...p} readOnly value={`${Number(v.width_m) * Number(v.length_m) * (Number(v.package_qty) || 0)} sqm`} />}
                </Field>
              ) : (
                <>
                  <Field label="Width (m)" error={fieldError("width_m")}>{(p) => <Input {...p} inputMode="decimal" value={v.width_m} onChange={(e) => set("width_m", e.target.value.trim())} />}</Field>
                  <Field label="Length (m)" error={fieldError("length_m")}>{(p) => <Input {...p} inputMode="decimal" value={v.length_m} onChange={(e) => set("length_m", e.target.value.trim())} />}</Field>
                  <Field label="Area (sqm)" help={v.width_m && v.length_m ? `Width x length: ${Number(v.width_m) * Number(v.length_m) || 0} sqm.` : "When there is no width and length."} error={fieldError("area_sqm")}>
                    {(p) => <Input {...p} inputMode="decimal" disabled={Boolean(v.width_m && v.length_m)} value={v.width_m && v.length_m ? "" : v.area_sqm} onChange={(e) => set("area_sqm", e.target.value.trim())} />}
                  </Field>
                  <Field label="Complimentary Space (sqm)" help="Free space, not charged." error={fieldError("complimentary_sqm")}>{(p) => <Input {...p} inputMode="decimal" value={v.complimentary_sqm} onChange={(e) => set("complimentary_sqm", e.target.value.trim())} />}</Field>
                </>
              )}
            </FieldGrid>
          </Section>
          <Section title="Price">
            <FieldGrid>
              <Field label={packageSelected ? `Price per Package (${v.currency})` : `${standLabel(v.stand_type)} Rate per sqm (${v.currency})`} required help="From the quotation settings; change it for this company if needed." error={fieldError("stand_rate")}>
                {(p) => <Input {...p} inputMode="decimal" value={v.stand_rate} onChange={(e) => set("stand_rate", e.target.value.trim())} />}
              </Field>
              {isShell(v.stand_type) && !packageSelected ? (
                <Field label={`${standLabel(rawOf(v.stand_type))} Rate per sqm (${v.currency})`} help="The discount is a share of the raw space cost." error={fieldError("raw_rate")}>
                  {(p) => <Input {...p} inputMode="decimal" value={v.raw_rate} onChange={(e) => set("raw_rate", e.target.value.trim())} />}
                </Field>
              ) : null}
            </FieldGrid>
          </Section>
          <Section title="Discounts">
            <div className="flex flex-col gap-3">
              {v.discounts.map((d, i) => (
                <div key={i} className="grid grid-cols-[minmax(0,1fr)_120px_160px_auto] items-end gap-3 max-sm:grid-cols-2">
                  <Field label={i === 0 ? "Discount" : "Other Discount"} error={fieldError(`discount_${i}`)}>
                    {(p) =>
                      i === 0 ? (
                        <Select {...p} value={d.label} onChange={(e) => setDiscount(i, { label: e.target.value })}>
                          {DISCOUNT_LABELS.map((l) => <option key={l} value={l}>{l}</option>)}
                        </Select>
                      ) : (
                        <Input {...p} value={d.label} maxLength={60} placeholder="Name, e.g. Loyalty Discount" onChange={(e) => setDiscount(i, { label: e.target.value })} />
                      )
                    }
                  </Field>
                  <Field label="By">
                    {(p) => (
                      <Select {...p} value={d.mode} onChange={(e) => setDiscount(i, { mode: e.target.value as Mode })}>
                        <option value="percent">Percent</option>
                        <option value="amount">Amount</option>
                      </Select>
                    )}
                  </Field>
                  <Field label={d.mode === "percent" ? "% of raw space cost" : `Amount (${v.currency})`}>
                    {(p) => <Input {...p} inputMode="decimal" value={d.value} placeholder="0" onChange={(e) => setDiscount(i, { value: e.target.value.trim() })} />}
                  </Field>
                  <Button variant="ghost" aria-label={`Remove discount ${i + 1}`} disabled={i === 0} onClick={() => set("discounts", v.discounts.filter((_, j) => j !== i))}><Trash2 aria-hidden /></Button>
                </div>
              ))}
              {serverError?.fields.discounts ? <p className="text-[12px] text-required">{serverError.fields.discounts}</p> : null}
              <div>
                <Button variant="ghost" size="sm" disabled={v.discounts.length >= 2} onClick={() => set("discounts", [...v.discounts, { label: "", mode: "percent", value: "" }])}><Plus aria-hidden />Add Another Discount</Button>
              </div>
            </div>
          </Section>
          <Section title="Tax and Total">
            <FieldGrid>
              <div className="flex flex-col justify-end gap-1 pb-2">
                <label className="flex items-center gap-2 text-[13px]">
                  <Checkbox checked={v.vat} disabled={vatIncluded} onCheckedChange={(c) => set("vat", c === true)} />
                  VAT {Number(settings.vat_rate)}% on a {settings.vat_base_num}/{settings.vat_base_den} tax base
                </label>
                {vatIncluded ? <p className="text-[12px] text-muted">The {v.currency} prices already include VAT.</p> : fieldError("vat") ? <p role="alert" className="text-[12px] text-danger">{fieldError("vat")}</p> : null}
              </div>
              <div className="flex items-end pb-2">
                <label className="flex items-center gap-2 text-[13px]">
                  <Checkbox checked={v.pph} onCheckedChange={(c) => set("pph", c === true)} />
                  PPh {Number(settings.pph_rate)}% withheld by the exhibitor
                </label>
              </div>
              {v.vat ? (
                <Field label={`VAT Amount (${v.currency})`} help="Empty: computed from the rate." error={fieldError("vat_amount")}>
                  {(p) => <Input {...p} inputMode="decimal" value={v.vat_amount} onChange={(e) => set("vat_amount", e.target.value.trim())} />}
                </Field>
              ) : null}
              <Field label={`Rounded Price (${v.currency})`} help="The total to show, after tax. The cost, VAT, and PPh adjust to it." error={fieldError("rounded_total")}>
                {(p) => <Input {...p} inputMode="decimal" value={v.rounded_total} onChange={(e) => set("rounded_total", e.target.value.trim())} />}
              </Field>
            </FieldGrid>
          </Section>
          <Section title="Terms of Payment">
            <div className="flex flex-col gap-3">
              {v.terms.map((t, i) => (
                <div key={i} className="grid grid-cols-[minmax(0,1fr)_120px_140px_160px_auto] items-end gap-3 max-sm:grid-cols-2">
                  <Field label={`Term ${i + 1}`}>{(p) => <Input {...p} value={t.label} maxLength={60} onChange={(e) => setTerm(i, { label: e.target.value })} />}</Field>
                  <Field label="By">
                    {(p) => (
                      <Select {...p} value={t.mode} onChange={(e) => setTerm(i, { mode: e.target.value as Mode })}>
                        <option value="percent">Percent</option>
                        <option value="amount">Amount</option>
                      </Select>
                    )}
                  </Field>
                  <Field label={t.mode === "percent" ? "%" : `Amount (${v.currency})`}>{(p) => <Input {...p} inputMode="decimal" value={t.value} onChange={(e) => setTerm(i, { value: e.target.value.trim() })} />}</Field>
                  <Field label="Date">{(p) => <Input {...p} type="date" value={t.due_on} onChange={(e) => setTerm(i, { due_on: e.target.value })} />}</Field>
                  <Button variant="ghost" aria-label={`Remove term ${i + 1}`} disabled={v.terms.length === 1} onClick={() => { setTermsTouched(true); set("terms", v.terms.filter((_, j) => j !== i)); }}><Trash2 aria-hidden /></Button>
                </div>
              ))}
              <p className="text-[12px] text-label">Amount terms are taken first; the percentage terms share the rest.</p>
              {fieldError("terms") ? <p className="text-[12px] text-required">{fieldError("terms")}</p> : null}
              <div>
                <Button variant="ghost" size="sm" disabled={v.terms.length >= 10} onClick={() => { setTermsTouched(true); set("terms", [...v.terms, { label: "", mode: "percent", value: "", due_on: "" }]); }}><Plus aria-hidden />Add Term</Button>
              </div>
            </div>
          </Section>
          <Section title="Letter" defaultOpen={Boolean(from)}>
            <FieldGrid>
              <Field label="Date" help="Today when empty. The terms follow the date unless changed.">
                {(p) => <Input {...p} type="date" value={v.issued_on} onChange={(e) => changeDate(e.target.value)} />}
              </Field>
              <Field label="Include" className="md:col-span-2" help={`Empty uses the ${isShell(v.stand_type) ? "shell scheme" : "raw space"} inclusions from the settings.`}>
                {(p) => <Input {...p} value={v.includes} maxLength={1000} onChange={(e) => set("includes", e.target.value)} />}
              </Field>
              <Field label="Notes" className="md:col-span-2 lg:col-span-3" help="Extra lines printed under the price.">{(p) => <Textarea {...p} rows={2} value={v.notes} maxLength={2000} onChange={(e) => set("notes", e.target.value)} />}</Field>
            </FieldGrid>
          </Section>
          <Section title="Sales Note">
            <Field label="Sales Note" help="For the team only. Not printed on the PDF.">{(p) => <Textarea {...p} rows={3} value={v.sales_note} maxLength={5000} onChange={(e) => set("sales_note", e.target.value)} />}</Field>
          </Section>
          <FormActions>
            <Button asChild variant="ghost"><Link to="/app/exhibitor-leads/$leadId" params={{ leadId }} search={{ tab: "quotations" }}>Cancel</Link></Button>
            <Button variant="primary" disabled={!valid || !preview || unsigned} loading={busy} onClick={() => void create()}>Create Quotation</Button>
          </FormActions>
        </Panel>
        <aside className="xl:sticky xl:top-4 xl:self-start">
          <Panel>
            <PanelHeader title={preview ? `Summary · ${preview.number}` : "Summary"} />
            <div className="p-5" aria-live="polite">
              {!valid ? (
                <p className="text-[13px] text-label">Fill in the size and the terms to see the price.</p>
              ) : serverError ? (
                <p role="alert" className="text-[13px] text-required">{serverError.message}{Object.values(serverError.fields).length ? `: ${Object.values(serverError.fields).join(" ")}` : ""}</p>
              ) : preview ? (
                <>
                  <QuotationSummary q={preview} />
                  <p className="mt-4 text-[12px] text-label">The number is taken when you create the quotation; another one made meanwhile may take it first.</p>
                </>
              ) : (
                <p className="text-[13px] text-label">Computing</p>
              )}
            </div>
          </Panel>
        </aside>
      </div>
    </Page>
  );
}
