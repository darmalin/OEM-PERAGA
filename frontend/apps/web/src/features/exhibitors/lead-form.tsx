import type { ReactNode } from "react";
import type { FieldErrors, UseFormRegister } from "react-hook-form";

import { COUNTRIES } from "@/lib/countries";
import { Field, FieldGrid, Section } from "@/ui/field";
import { Input, Select, Textarea } from "@/ui/input";

export interface ExhibitorLeadValues {
  /** Only the new-lead form edits it; a lead never changes edition. */
  edition_id: string;
  /** Only the new-lead form sets it; afterwards the owner changes on its own page. */
  lead_owner_id: string;
  exhibitor_code: string;
  company_name: string;
  salutation: "" | "Mr." | "Ms.";
  address: string;
  city: string;
  post_code: string;
  country: string;
  phone: string;
  fax: string;
  website: string;
  contact_name: string;
  job_title: string;
  email: string;
  notification_email: string;
  intended_exhibits: string;
  product_categories: string;
  booth_preference: string;
  budget_estimate: string;
  notes: string;
}

/** Optional text fields; empty is sent as null. */
const OPTIONAL = [
  "exhibitor_code", "address", "city", "post_code", "country", "phone", "fax", "website", "job_title",
  "notification_email", "intended_exhibits", "product_categories", "booth_preference", "budget_estimate", "notes",
] as const;

export const LEAD_FIELDS = ["company_name", "salutation", "contact_name", "email", ...OPTIONAL] as const;

export const emptyLead: ExhibitorLeadValues = {
  edition_id: "", lead_owner_id: "", company_name: "", salutation: "", contact_name: "", email: "",
  ...(Object.fromEntries(OPTIONAL.map((k) => [k, ""])) as Record<(typeof OPTIONAL)[number], string>),
};

/** Form values of a saved lead: null becomes empty text. */
export function leadValues(l: { edition_id: string; lead_owner_id: string | null; company_name: string; salutation: string | null; contact_name: string; email: string } & Record<(typeof OPTIONAL)[number], string | null>): ExhibitorLeadValues {
  return {
    edition_id: l.edition_id,
    lead_owner_id: l.lead_owner_id ?? "",
    company_name: l.company_name,
    salutation: l.salutation === "Mr." || l.salutation === "Ms." ? l.salutation : "",
    contact_name: l.contact_name,
    email: l.email,
    ...(Object.fromEntries(OPTIONAL.map((k) => [k, l[k] ?? ""])) as Record<(typeof OPTIONAL)[number], string>),
  };
}

/** Empty text is sent as null so a cleared field is cleared on the server too. */
export function leadBody(v: ExhibitorLeadValues) {
  const text = (s: string) => s.trim() || null;
  return {
    company_name: v.company_name.trim(),
    salutation: v.salutation || null,
    contact_name: v.contact_name.trim(),
    email: v.email.trim(),
    ...(Object.fromEntries(OPTIONAL.map((k) => [k, text(v[k])])) as Record<(typeof OPTIONAL)[number], string | null>),
  };
}

// Sections and order follow the old Add Exhibitor form (owner request 2026-12-05).
export function ExhibitorLeadFields({
  register,
  errors,
  readOnly,
  edition,
  owner,
}: {
  register: UseFormRegister<ExhibitorLeadValues>;
  errors: FieldErrors<ExhibitorLeadValues>;
  readOnly?: boolean;
  edition: ReactNode;
  owner?: ReactNode;
}) {
  return (
    <>
      <Section title="Exhibitor">
        <FieldGrid>
          <Field label="Exhibitor Code" help="Unique in the edition." error={errors.exhibitor_code?.message}>
            {(p) => <Input {...p} readOnly={readOnly} {...register("exhibitor_code")} />}
          </Field>
          <Field label="Company Name" required error={errors.company_name?.message}>
            {(p) => <Input {...p} readOnly={readOnly} {...register("company_name", { required: "Enter the company name." })} />}
          </Field>
          {edition}
          <Field label="Address" className="md:col-span-2 lg:col-span-3" error={errors.address?.message}>
            {(p) => <Textarea {...p} readOnly={readOnly} {...register("address")} />}
          </Field>
          <Field label="City" error={errors.city?.message}>
            {(p) => <Input {...p} readOnly={readOnly} {...register("city")} />}
          </Field>
          <Field label="Post Code" error={errors.post_code?.message}>
            {(p) => <Input {...p} readOnly={readOnly} {...register("post_code")} />}
          </Field>
          <Field label="Country" error={errors.country?.message}>
            {(p) => (
              <Select {...p} disabled={readOnly} {...register("country")}>
                <option value="">Not set</option>
                {COUNTRIES.map((c) => (
                  <option key={c.value} value={c.value}>{c.label}</option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Phone" error={errors.phone?.message}>
            {(p) => <Input {...p} type="tel" readOnly={readOnly} {...register("phone")} />}
          </Field>
          <Field label="Fax" error={errors.fax?.message}>
            {(p) => <Input {...p} type="tel" readOnly={readOnly} {...register("fax")} />}
          </Field>
          <Field label="Website" error={errors.website?.message}>
            {(p) => <Input {...p} inputMode="url" readOnly={readOnly} {...register("website")} />}
          </Field>
          {owner}
        </FieldGrid>
      </Section>
      <Section title="Main PIC">
        <FieldGrid>
          <Field label="Mr./Ms." error={errors.salutation?.message}>
            {(p) => (
              <Select {...p} disabled={readOnly} {...register("salutation")}>
                <option value="">Not set</option>
                <option value="Mr.">Mr.</option>
                <option value="Ms.">Ms.</option>
              </Select>
            )}
          </Field>
          <Field label="Contact Name" required error={errors.contact_name?.message}>
            {(p) => <Input {...p} readOnly={readOnly} {...register("contact_name", { required: "Enter the contact name." })} />}
          </Field>
          <Field label="Job Title" error={errors.job_title?.message}>
            {(p) => <Input {...p} readOnly={readOnly} {...register("job_title")} />}
          </Field>
          <Field label="Email" required error={errors.email?.message}>
            {(p) => <Input {...p} type="email" readOnly={readOnly} {...register("email", { required: "Enter an email address." })} />}
          </Field>
          <Field label="Secondary Email" help="For admin and updates, as on the Application and Contract Form." error={errors.notification_email?.message}>
            {(p) => <Input {...p} type="email" readOnly={readOnly} {...register("notification_email")} />}
          </Field>
        </FieldGrid>
      </Section>
      <Section title="Sales">
        <FieldGrid>
          <Field label="Budget Estimate" help="In the edition currency." error={errors.budget_estimate?.message}>
            {(p) => <Input {...p} inputMode="decimal" readOnly={readOnly} {...register("budget_estimate", { pattern: { value: /^\d+(\.\d{1,2})?$/, message: "Enter an amount, e.g. 25000000." } })} />}
          </Field>
          <Field label="Product Categories" className="md:col-span-2" error={errors.product_categories?.message}>
            {(p) => <Textarea {...p} readOnly={readOnly} {...register("product_categories")} />}
          </Field>
          <Field label="Intended Exhibits" className="md:col-span-2 lg:col-span-3" help="What the exhibitor plans to show." error={errors.intended_exhibits?.message}>
            {(p) => <Textarea {...p} readOnly={readOnly} {...register("intended_exhibits")} />}
          </Field>
          <Field label="Booth Preference" className="md:col-span-2 lg:col-span-3" help="Size, location, or hall the exhibitor asked for." error={errors.booth_preference?.message}>
            {(p) => <Textarea {...p} readOnly={readOnly} {...register("booth_preference")} />}
          </Field>
          <Field label="Remarks" className="md:col-span-2 lg:col-span-3" error={errors.notes?.message}>
            {(p) => <Textarea {...p} readOnly={readOnly} {...register("notes")} />}
          </Field>
        </FieldGrid>
      </Section>
    </>
  );
}
