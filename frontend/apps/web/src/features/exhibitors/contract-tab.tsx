import { api, ApiError, call, downloadFile, upload } from "@ems/api";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Download, FileUp, RotateCcw } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { can, useMe } from "@/lib/auth";
import { handleFormError } from "@/lib/forms";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { notifyError, notifySuccess } from "@/lib/notify";
import { Button } from "@/ui/button";
import { Field, FieldGrid, Section } from "@/ui/field";
import { Indicator } from "@/ui/indicator";
import { Input, Select, Textarea } from "@/ui/input";
import { Facts, FormActions } from "@/ui/page";
import { EmptyState, ErrorState, FormSkeleton } from "@/ui/states";

import { type Contract, contractQuery, type ExhibitorLead, isExhibitor } from "./queries";

interface ContractValues {
  pic_salutation: "" | "Mr." | "Ms.";
  pic_name: string;
  pic_job_title: string;
  pic_phone: string;
  company_address: string;
  tax_id_type: "" | "NPWP" | "KTP";
  tax_id: string;
  booth_price: string;
  discount_amount: string;
}

const FIELDS = ["pic_salutation", "pic_name", "pic_job_title", "pic_phone", "company_address", "tax_id_type", "tax_id", "booth_price", "discount_amount"] as const;

const toValues = (c: Contract): ContractValues => ({
  pic_salutation: (c.pic_salutation ?? "") as ContractValues["pic_salutation"],
  pic_name: c.pic_name ?? "",
  pic_job_title: c.pic_job_title ?? "",
  pic_phone: c.pic_phone ?? "",
  company_address: c.company_address ?? "",
  tax_id_type: (c.tax_id_type ?? "") as ContractValues["tax_id_type"],
  tax_id: c.tax_id ?? "",
  booth_price: c.booth_price,
  discount_amount: c.discount_amount,
});

/** The contract made at Convert: filled in the portal (or here), signed PDF, then read-only. */
export function ContractTab({ lead, timezone }: { lead: ExhibitorLead; timezone?: string }) {
  const q = useQuery({ ...contractQuery(lead.id), enabled: isExhibitor(lead.stage) });
  if (!isExhibitor(lead.stage)) {
    return <EmptyState title="The contract is created when the lead is converted to an exhibitor." />;
  }
  if (q.isPending) return <FormSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <ContractBody key={q.data.version} contract={q.data} timezone={timezone} />;
}

function ContractBody({ contract: c, timezone }: { contract: Contract; timezone?: string }) {
  const me = useMe();
  const signed = c.status === "SIGNED";
  return (
    <>
      <Section title="Contract" aside={<Indicator value={c.status} group="contract_status" />}>
        <Facts
          items={[
            ["Number", <span key="n" className="tabular">{c.contract_number}</span>],
            ["Booth", c.booth_code ?? null],
            ...(c.form?.stand_label ? ([["Stand", c.form.stand_label]] as [string, string][]) : []),
            ...(c.form?.area_sqm
              ? ([["Area", `${c.form.width_m && c.form.length_m ? `${Number(c.form.width_m)} m x ${Number(c.form.length_m)} m = ` : ""}${Number(c.form.area_sqm)} sqm`]] as [string, string][])
              : []),
            ["Booth Price", formatMoney(c.booth_price, c.currency)],
            ["Discount", formatMoney(c.discount_amount, c.currency)],
            ...(Number(c.vat_rate) > 0
              ? ([["VAT", `${formatMoney(c.vat_amount, c.currency)} (${Number(c.vat_rate)}% on ${c.vat_base_num}/${c.vat_base_den})`]] as [string, string][])
              : []),
            ...(Number(c.pph_rate) > 0 ? ([["PPh", `- ${formatMoney(c.pph_amount, c.currency)} (${Number(c.pph_rate)}%, withheld by the exhibitor)`]] as [string, string][]) : []),
            ["Total", <span key="t" className="font-medium">{formatMoney(c.total_amount, c.currency)}</span>],
            ...(c.quotation_number ? ([["Quotation", c.quotation_number]] as [string, string][]) : []),
            ...(signed ? ([["Signed", formatDateTime(c.signed_at, timezone)]] as [string, string][]) : []),
          ]}
        />
        {(c.payment_terms ?? []).length > 0 ? (
          <table className="mt-4 w-full max-w-[560px] text-[13px]">
            <caption className="mb-1 text-left text-label">Terms of payment from the quotation</caption>
            <tbody>
              {(c.payment_terms ?? []).map((t) => (
                <tr key={t.label} className="border-b border-line last:border-0">
                  <td className="py-1.5 pr-3">{t.label}</td>
                  <td className="py-1.5 pr-3 text-right tabular">{Number(t.percent)}%</td>
                  <td className="py-1.5 pr-3 text-right tabular">{formatMoney(t.amount, c.currency)}</td>
                  <td className="py-1.5 tabular">{t.due_on ? formatDate(t.due_on) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
        <FormDownload contract={c} />
      </Section>
      {signed ? <SignedCopy contract={c} /> : can(me, "exhibitor_lead.update") ? (
        <>
          <ContractForm contract={c} />
          <SignedUpload contract={c} />
        </>
      ) : (
        <Section title="Contract Details">
          <Facts items={[["Contact Person", contactPerson(c)], ["Job Title", c.pic_job_title ?? null], ["Telp.", c.pic_phone ?? null], ["Address", c.company_address], taxId(c)]} />
          <TaxIdCard contract={c} />
        </Section>
      )}
    </>
  );
}

function ContractForm({ contract: c }: { contract: Contract }) {
  const queryClient = useQueryClient();
  const form = useForm<ContractValues>({ defaultValues: toValues(c) });
  const { errors, isDirty, isSubmitting } = form.formState;
  const save = form.handleSubmit(async (v) => {
    try {
      const updated = await call(
        api.PATCH("/api/v1/exhibitor-leads/{lead_id}/contract", {
          params: { path: { lead_id: c.exhibitor_lead_id } },
          body: { pic_salutation: v.pic_salutation || null, pic_name: v.pic_name, pic_job_title: v.pic_job_title, pic_phone: v.pic_phone, company_address: v.company_address, tax_id_type: v.tax_id_type || null, tax_id: v.tax_id, booth_price: v.booth_price, discount_amount: v.discount_amount || "0", version: c.version },
        }),
      );
      queryClient.setQueryData(contractQuery(c.exhibitor_lead_id).queryKey, updated);
      // The lead keeps the same agreed price as its Draft contract.
      void queryClient.invalidateQueries({ queryKey: ["exhibitor-lead", c.exhibitor_lead_id], exact: true });
      notifySuccess("Contract saved", updated.contract_number ?? undefined);
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") void queryClient.invalidateQueries({ queryKey: contractQuery(c.exhibitor_lead_id).queryKey });
      handleFormError(e, form.setError, FIELDS);
    }
  });
  return (
    <form onSubmit={save} noValidate>
      <Section title="Contract Details">
        <FieldGrid>
          <Field label="Mr./Ms." error={errors.pic_salutation?.message}>
            {(p) => (
              <Select {...p} {...form.register("pic_salutation")}>
                <option value="">Not set</option>
                <option value="Mr.">Mr.</option>
                <option value="Ms.">Ms.</option>
              </Select>
            )}
          </Field>
          <Field label="Contact Person" help="Who signs for the exhibitor. Required before signing." error={errors.pic_name?.message}>
            {(p) => <Input {...p} {...form.register("pic_name")} />}
          </Field>
          <Field label="Job Title" error={errors.pic_job_title?.message}>
            {(p) => <Input {...p} {...form.register("pic_job_title")} />}
          </Field>
          <Field label="Telp." error={errors.pic_phone?.message}>
            {(p) => <Input {...p} type="tel" {...form.register("pic_phone")} />}
          </Field>
          <Field label="Tax ID Type" help="The company's NPWP, or the signer's KTP when the company has none." error={errors.tax_id_type?.message}>
            {(p) => (
              <Select {...p} {...form.register("tax_id_type")}>
                <option value="">Not set</option>
                <option value="NPWP">NPWP</option>
                <option value="KTP">KTP</option>
              </Select>
            )}
          </Field>
          <Field label="Tax ID Number" error={errors.tax_id?.message}>
            {(p) => <Input {...p} inputMode="numeric" {...form.register("tax_id")} />}
          </Field>
          <Field label="Booth Price" required help={`In ${c.currency}. The price agreed with the exhibitor; it can change until the contract is signed.`} error={errors.booth_price?.message}>
            {(p) => <Input {...p} inputMode="decimal" {...form.register("booth_price", { required: "Enter the booth price.", pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Enter an amount, e.g. 45000000." } })} />}
          </Field>
          <Field label="Discount" help={`In ${c.currency}. The total is the booth price minus the discount${Number(c.vat_rate) > 0 ? ", plus VAT" : ""}${Number(c.pph_rate) > 0 ? ", less PPh" : ""}.`} error={errors.discount_amount?.message}>
            {(p) => <Input {...p} inputMode="decimal" {...form.register("discount_amount", { pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Enter an amount, e.g. 2500000." } })} />}
          </Field>
          <Field label="Company Address" className="md:col-span-2 lg:col-span-3" help="Required before signing." error={errors.company_address?.message}>
            {(p) => <Textarea {...p} {...form.register("company_address")} />}
          </Field>
        </FieldGrid>
        <TaxIdCard contract={c} />
      </Section>
      <FormActions>
        <Button type="button" variant="ghost" disabled={!isDirty} onClick={() => form.reset(toValues(c))}>Discard Changes</Button>
        <Button type="submit" variant="primary" disabled={!isDirty} loading={isSubmitting}>Save Contract</Button>
      </FormActions>
    </form>
  );
}

/** For an exhibitor who sent the signed copy by chat or email instead of the portal. */
function SignedUpload({ contract: c }: { contract: Contract }) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async () => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    form.append("version", String(c.version));
    setBusy(true);
    try {
      const updated = await upload<Contract>(`/api/v1/exhibitor-leads/${c.exhibitor_lead_id}/contract/signed-copy`, form);
      queryClient.setQueryData(contractQuery(c.exhibitor_lead_id).queryKey, updated);
      void queryClient.invalidateQueries({ queryKey: ["exhibitor-lead", c.exhibitor_lead_id, "payments"] });
      notifySuccess("Contract signed", updated.contract_number ?? undefined);
    } catch (e) {
      if (e instanceof ApiError) setError(Object.values(e.fields)[0] ?? null);
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Section title="Signed Copy">
      <p className="mb-3 max-w-2xl text-[13px] text-muted">
        Upload the PDF the exhibitor signed. The contract becomes Signed and can no longer change. Save PIC Name and Company Address first.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Signed PDF" error={error ?? undefined} help="PDF, up to 10 MB.">
          {(p) => <Input {...p} type="file" accept="application/pdf,.pdf" className="py-1" onChange={(e) => { setError(null); setFile(e.target.files?.[0] ?? null); }} />}
        </Field>
        <Button type="button" variant="primary" disabled={!file} loading={busy} onClick={() => void send()}>
          <FileUp aria-hidden />Upload and Sign
        </Button>
      </div>
    </Section>
  );
}

const contactPerson = (c: Contract) => [c.pic_salutation, c.pic_name].filter(Boolean).join(" ") || null;

/** The Application and Contract Form as it stands, the same PDF the exhibitor prints. */
function FormDownload({ contract: c }: { contract: Contract }) {
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      await downloadFile(`/api/v1/exhibitor-leads/${c.exhibitor_lead_id}/contract/form`);
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-4">
      <Button size="sm" loading={busy} onClick={() => void download()}>
        <Download aria-hidden />Application and Contract Form
      </Button>
      <p className="mt-1 text-[12px] text-label">Company details come from the lead; the exhibitor checks them in the portal before printing.</p>
    </div>
  );
}

function taxId(c: Contract): [string, string | null] {
  return [c.tax_id_type ? `Tax ID (${c.tax_id_type})` : "Tax ID", c.tax_id];
}

/** The NPWP or KTP card the exhibitor attached in the portal. Personal data: download only. */
function TaxIdCard({ contract: c }: { contract: Contract }) {
  if (!c.has_tax_id_file) return null;
  const download = async () => {
    try {
      // The server names the file (ktp-<lead>.png), never the uploader's name.
      await downloadFile(`/api/v1/exhibitor-leads/${c.exhibitor_lead_id}/contract/tax-id-file`);
    } catch (e) {
      notifyError(e);
    }
  };
  return (
    <div className="mt-4">
      <Button type="button" onClick={() => void download()}>
        <Download aria-hidden />Download {c.tax_id_type ?? "Tax ID"} Card
      </Button>
    </div>
  );
}

function SignedCopy({ contract: c }: { contract: Contract }) {
  const me = useMe();
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      await downloadFile(`/api/v1/exhibitor-leads/${c.exhibitor_lead_id}/contract/signed-copy`, `${c.contract_number ?? "contract"}-signed.pdf`);
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Section title="Contract Details">
      <Facts items={[["Contact Person", contactPerson(c)], ["Address", c.company_address], taxId(c), ["Signed File", c.signed_file_name]]} />
      <TaxIdCard contract={c} />
      <div className="mt-4 flex flex-wrap gap-2">
        <Button loading={busy} onClick={() => void download()}>
          <Download aria-hidden />Download Signed PDF
        </Button>
        {can(me, "exhibitor.invite") ? (
          <Button asChild variant="ghost">
            <Link to="/app/exhibitor-leads/$leadId/contract-reopen" params={{ leadId: c.exhibitor_lead_id }}>
              <RotateCcw aria-hidden />Reopen Contract
            </Link>
          </Button>
        ) : null}
      </div>
    </Section>
  );
}
