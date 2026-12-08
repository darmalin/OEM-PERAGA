import { api, ApiError, call, upload } from "@ems/api";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { Upload } from "lucide-react";
import { useState } from "react";

import { type QuotationSigner, quotationSignerQuery } from "@/features/quotations/queries";
import { notifyError, notifySuccess } from "@/lib/notify";
import { Button } from "@/ui/button";
import { Field, FieldGrid, Section } from "@/ui/field";
import { Input } from "@/ui/input";
import { FormActions, Page, PageHead, Panel } from "@/ui/page";
import { ErrorState, FormSkeleton } from "@/ui/states";

export const Route = createFileRoute("/app/my-signature")({ component: MySignaturePage });

/** The sales person's own name, title, and signature, printed on the quotations they make
 * (owner request 2026-12-07). Needed before making one. */
function MySignaturePage() {
  const signer = useQuery(quotationSignerQuery());
  return (
    <Page className="max-w-[760px]">
      <PageHead title="My Signature" meta="Printed at the bottom of the quotations you make. Quotations already made keep the signature they had." />
      {signer.isPending ? <Panel><FormSkeleton /></Panel> : signer.isError ? <Panel><ErrorState error={signer.error} onRetry={() => void signer.refetch()} /></Panel> : <SignerForm signer={signer.data} />}
    </Page>
  );
}

function SignerForm({ signer }: { signer: QuotationSigner }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(signer.name ?? "");
  const [title, setTitle] = useState(signer.title ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [fileBusy, setFileBusy] = useState(false);
  const [shown, setShown] = useState(0);
  const update = (out: QuotationSigner) => queryClient.setQueryData(quotationSignerQuery().queryKey, out);

  const save = async () => {
    if (!name.trim()) {
      setErrors({ name: "Enter your name as it should be printed." });
      return;
    }
    setBusy(true);
    try {
      update(await call(api.PUT("/api/v1/quotation-signer", { body: { name: name.trim(), title: title.trim() || null } })));
      setErrors({});
      notifySuccess("Name and title saved");
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fields);
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    if (!file) return;
    setFileBusy(true);
    try {
      const form = new FormData();
      form.set("file", file);
      update(await upload<QuotationSigner>("/api/v1/quotation-signer/signature", form));
      setShown((n) => n + 1);
      notifySuccess("Signature saved");
    } catch (e) {
      notifyError(e);
    } finally {
      setFileBusy(false);
    }
  };

  return (
    <Panel>
      {!signer.ready ? (
        <p className="mx-5 mt-5 rounded-[8px] bg-[var(--amber-bg)] px-4 py-3 text-[13px] text-[var(--amber-fg)]">
          You can make quotations once your name and signature are saved.
        </p>
      ) : null}
      <Section title="Name and Title">
        <FieldGrid>
          <Field label="Name" required help="As printed under the signature." error={errors.name}>
            {(p) => <Input {...p} value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Field label="Title" help="e.g. Sales & Marketing." error={errors.title}>
            {(p) => <Input {...p} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />}
          </Field>
        </FieldGrid>
        <FormActions>
          <Button variant="primary" loading={busy} onClick={() => void save()}>Save Name</Button>
        </FormActions>
      </Section>
      <Section title="Signature">
        <Field label="Signature Image" help={signer.name ? "PNG or JPEG, up to 2 MB, on a white or clear background." : "Save your name first."}>
          {(p) => (
            <div className="flex max-w-[480px] gap-2">
              <Input {...p} type="file" accept="image/png,image/jpeg" disabled={!signer.name} className="min-w-0 py-1.5" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <Button disabled={!file} loading={fileBusy} onClick={() => void send()}><Upload aria-hidden />Upload</Button>
            </div>
          )}
        </Field>
        {signer.has_signature ? (
          <img src={`/api/v1/quotation-signer/signature?v=${shown}`} alt="Your current signature" className="mt-4 h-20 rounded-[8px] border border-line bg-white object-contain p-1" />
        ) : null}
      </Section>
    </Panel>
  );
}
