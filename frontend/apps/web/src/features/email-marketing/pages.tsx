import { api, call, type Schemas } from "@ems/api";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { canGlobal, useMe } from "@/lib/auth";
import { handleFormError } from "@/lib/forms";
import { ACCOUNT_FIELDS, accountBody, AccountFields, type AccountValues, emptyAccount } from "@/routes/system/email-accounts/-form";
import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Select } from "@/ui/input";
import { FormActions, Page, PageHead, Panel, PanelHeader } from "@/ui/page";
import { EmptyState, ErrorState, NoAccess, TableSkeleton } from "@/ui/states";

import { ActionError, params } from "./shared";
import { Campaigns, Leads, Reporting } from "./records";
import { Templates } from "./templates";

const titles = {
  templates: "Email Templates",
  leads: "Email Marketing Leads",
  campaigns: "Campaigns",
  reporting: "Reporting",
  setup: "Setup",
};

type Section = keyof typeof titles;

export function MarketingPage({ section }: { section: Section }) {
  const me = useMe();
  const allowed = canGlobal(me, "email_marketing.access") && canGlobal(me, "email_marketing.workspace.read");
  const manage = canGlobal(me, "email_marketing.workspace.manage");
  const [selected, setSelected] = useState(() => localStorage.getItem("ems-marketing-workspace") ?? "");
  const workspaces = useQuery({
    queryKey: ["email-marketing", "workspaces"],
    queryFn: () => call(api.GET("/api/v1/email-marketing/workspaces")),
    enabled: allowed,
  });
  const workspace = workspaces.data?.find((item) => item.id === selected) ?? workspaces.data?.[0];

  return (
    <Page>
      <PageHead title={titles[section]} actions={section === "setup" && manage && allowed && (
        <Button asChild variant="secondary"><Link to="/app/email-marketing-settings">Manage workspaces</Link></Button>
      )} />
      {!allowed ? <Panel><NoAccess /></Panel> : workspaces.isPending ? <Panel><TableSkeleton rows={3} /></Panel> :
        workspaces.isError ? <Panel><ErrorState error={workspaces.error} onRetry={() => void workspaces.refetch()} /></Panel> :
        !workspace ? (
          <Panel><EmptyState title="No email marketing workspace is available." action={manage && (
            <Button asChild><Link to="/app/email-marketing-settings">Create workspace</Link></Button>
          )} /></Panel>
        ) : (
          <div className="space-y-4">
            <Field label="Workspace" className="max-w-sm">
              {(props) => (
                <Select {...props} value={workspace.id} onChange={(event) => {
                  const id = event.target.value;
                  setSelected(id);
                  localStorage.setItem("ems-marketing-workspace", id);
                }}>
                  {workspaces.data.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </Select>
              )}
            </Field>
            {section === "templates" && <Templates key={workspace.id} id={workspace.id} manage={manage} />}
            {section === "leads" && <Leads key={workspace.id} id={workspace.id} manage={manage} />}
            {section === "campaigns" && <Campaigns key={workspace.id} id={workspace.id} manage={manage} />}
            {section === "reporting" && <Reporting key={workspace.id} id={workspace.id} manage={manage} />}
            {section === "setup" && <Setup key={workspace.id} id={workspace.id} manage={manage && canGlobal(me, "email_account.manage")} />}
          </div>
        )}
    </Page>
  );
}


function Setup({ id, manage }: { id: string; manage: boolean }) {
  const [adding, setAdding] = useState(false);
  const cache = useQueryClient();
  const key = ["email-marketing", id, "smtp"];
  const smtp = useQuery({
    queryKey: key,
    queryFn: () => call(api.GET("/api/v1/email-marketing/workspaces/{workspace_id}/smtp", { params: params(id) })),
  });
  const assign = useMutation({
    mutationFn: (account_id: string | null) => call(api.PUT("/api/v1/email-marketing/workspaces/{workspace_id}/smtp", {
      params: params(id), body: { account_id },
    })),
    onSuccess: () => cache.invalidateQueries({ queryKey: key }),
  });
  const test = useMutation({
    mutationFn: (account_id: string) => call(api.POST("/api/v1/email-accounts/{account_id}/test", { params: { path: { account_id } } })),
  });
  const data = smtp.data;
  return (
    <div className="space-y-4">
      {manage && adding && <NewSmtpAccount id={id} close={() => setAdding(false)} />}
      <Panel>
      <PanelHeader title="SMTP account" actions={manage && (
        <Button onClick={() => setAdding(true)}>Add SMTP account</Button>
      )} />
      {smtp.isPending ? <TableSkeleton rows={2} /> : smtp.isError ? <ErrorState error={smtp.error} onRetry={() => void smtp.refetch()} /> :
        manage && data ? (
          <div className="space-y-4 p-5">
            <p className="text-sm text-muted">Choose which SMTP account will send campaigns from this workspace.</p>
            <Field label="Campaign SMTP account" className="max-w-md">
              {(props) => (
                <Select {...props} value={data.account_id ?? ""} disabled={assign.isPending}
                  onChange={(event) => assign.mutate(event.target.value || null)}>
                  <option value="">No account assigned</option>
                  {data.accounts.map((account) => (
                    <option key={account.id} value={account.id} disabled={!account.is_active}>
                      {account.name} · {account.from_address}{account.is_active ? "" : " (inactive)"}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <ActionError error={assign.error} />
            {data.accounts.map((account: Schemas["EmailAccountOut"]) => (
              <div key={account.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
                <div>
                  <div className="font-medium">{account.name}</div>
                  <div className="text-sm text-muted">{account.host}:{account.port} · {account.security}</div>
                  <div className="text-sm text-muted">{account.last_test_at ? account.last_test_ok ? "Last test passed" : "Last test failed" : "Not tested"}</div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" disabled={!account.is_active || test.isPending} onClick={() => test.mutate(account.id)}>Send test</Button>
                  <Button asChild variant="secondary"><Link to="/system/email-accounts/$accountId" params={{ accountId: account.id }}>Edit SMTP</Link></Button>
                </div>
              </div>
            ))}
            <ActionError error={test.error} />
            {test.isSuccess && <p role="status" className="text-sm text-muted">Test email queued for {test.data.recipient}.</p>}
          </div>
        ) : <EmptyState title={data?.account_id ? "A campaign SMTP account is assigned." : "No campaign SMTP account is assigned."} />}
      </Panel>
    </div>
  );
}

function NewSmtpAccount({ id, close }: { id: string; close: () => void }) {
  const cache = useQueryClient();
  const form = useForm<AccountValues>({ defaultValues: emptyAccount() });
  const submit = form.handleSubmit(async (values) => {
    try {
      await call(api.POST("/api/v1/email-marketing/workspaces/{workspace_id}/smtp/accounts", {
        params: params(id), body: accountBody(values),
      }));
      await cache.invalidateQueries({ queryKey: ["email-marketing", id, "smtp"] });
      void cache.invalidateQueries({ queryKey: ["email-accounts"] });
      close();
    } catch (error) {
      handleFormError(error, form.setError, ACCOUNT_FIELDS);
    }
  });

  return (
    <Panel>
      <PanelHeader title="New campaign SMTP account" />
      <form onSubmit={submit} noValidate>
        <AccountFields register={form.register} control={form.control} errors={form.formState.errors} editing={false} />
        <FormActions>
          <Button type="button" variant="secondary" onClick={close} disabled={form.formState.isSubmitting}>Cancel</Button>
          <Button type="submit" disabled={form.formState.isSubmitting}>Save SMTP account</Button>
        </FormActions>
      </form>
    </Panel>
  );
}
