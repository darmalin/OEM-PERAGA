import { api, ApiError, call, type Schemas } from "@ems/api";
import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { can, canGlobal, useMe } from "@/lib/auth";
import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Input, Select, Textarea } from "@/ui/input";
import { FormActions, Page, PageHead, Panel, PanelHeader } from "@/ui/page";
import { EmptyState, ErrorState, NoAccess, TableSkeleton } from "@/ui/states";

const path = "/api/v1/email-marketing/workspaces";
const detailPath = "/api/v1/email-marketing/workspaces/{workspace_id}";
const listQuery = queryOptions({
  queryKey: ["email-marketing", "workspaces"],
  queryFn: () => call(api.GET(path)),
});

type Workspace = Schemas["WorkspaceOut"];

export function EmailMarketingWorkspaces() {
  const me = useMe();
  const allowed = canGlobal(me, "email_marketing.access") && canGlobal(me, "email_marketing.workspace.read");
  const manage = allowed && canGlobal(me, "email_marketing.workspace.manage");
  const list = useQuery({ ...listQuery, enabled: allowed });
  const [editing, setEditing] = useState<string | null>(null);
  const detail = useQuery({
    queryKey: [...listQuery.queryKey, editing],
    queryFn: () => call(api.GET(detailPath, { params: { path: { workspace_id: editing! } } })),
    enabled: manage && editing !== null && editing !== "new",
  });

  return (
    <Page>
      <PageHead
        title="Marketing Settings"
        back={{ to: "/app/email-marketing/setup", label: "Email Marketing Setup" }}
        actions={manage && <Button onClick={() => setEditing("new")}>New workspace</Button>}
      />
      {!allowed ? <Panel><NoAccess /></Panel> : (
        <div className="space-y-5">
          {manage && editing && (
            <Panel>
              <PanelHeader title={editing === "new" ? "New workspace" : "Edit workspace"} />
              {editing === "new" || detail.data ? (
                <WorkspaceForm key={editing} workspace={editing === "new" ? undefined : detail.data} close={() => setEditing(null)} />
              ) : detail.isError ? (
                <ErrorState error={detail.error} onRetry={() => void detail.refetch()} />
              ) : <TableSkeleton rows={2} />}
            </Panel>
          )}
          <Panel>
            <PanelHeader title="Workspaces" />
            {list.isPending ? <TableSkeleton rows={3} /> : list.isError ? (
              <ErrorState error={list.error} onRetry={() => void list.refetch()} />
            ) : list.data.length === 0 ? (
              <EmptyState title="No email marketing workspaces are available." />
            ) : (
              <ul className="divide-y divide-line">
                {list.data.map((workspace) => (
                  <li key={workspace.id} className="flex items-center justify-between gap-4 px-5 py-3">
                    <div className="min-w-0">
                      <div className="font-medium break-words">{workspace.name}</div>
                      {workspace.country && <div className="text-sm text-muted">{workspace.country}</div>}
                    </div>
                    {manage && (
                      <Button variant="secondary" onClick={() => setEditing(workspace.id)} aria-label={`Edit ${workspace.name}`}>Edit</Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      )}
    </Page>
  );
}

function WorkspaceForm({ workspace, close }: { workspace?: Workspace; close: () => void }) {
  const me = useMe();
  const queryClient = useQueryClient();
  const [exhibitionId, setExhibitionId] = useState(workspace?.exhibition_id ?? "");
  const exhibitions = useQuery({
    queryKey: ["email-marketing", "exhibitions"],
    queryFn: () => call(api.GET("/api/v1/exhibitions", { params: { query: { page_size: 100 } } })),
    enabled: can(me, "exhibition.read"),
  });
  const canLink = exhibitions.isSuccess;
  const save = useMutation({
    mutationFn: (body: Schemas["WorkspaceCreate"]) => workspace
      ? call(api.PATCH(detailPath, { params: { path: { workspace_id: workspace.id } }, body }))
      : call(api.POST(path, { body })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: listQuery.queryKey });
      close();
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const name = String(fields.get("name") ?? "").trim();
    const country = String(fields.get("country") ?? "").trim() || null;
    const memberEmails = String(fields.get("members") ?? "").split(/[\s,]+/).filter(Boolean);
    const previousEmails = workspace?.member_emails ?? [];
    const membersChanged = memberEmails.join("\n") !== previousEmails.join("\n");
    save.mutate({
      name,
      country,
      ...(canLink && exhibitionId !== (workspace?.exhibition_id ?? "") ? { exhibition_id: exhibitionId || null } : {}),
      ...(membersChanged ? { member_emails: memberEmails } : {}),
    });
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={save.isPending} className="grid gap-4 p-5 md:grid-cols-2">
        <Field label="Workspace name" required>
          {(props) => <Input {...props} name="name" defaultValue={workspace?.name} maxLength={160} required />}
        </Field>
        <Field label="Country (optional)">
          {(props) => <Input {...props} name="country" defaultValue={workspace?.country ?? ""} maxLength={100} />}
        </Field>
        {canLink && (
          <Field label="Exhibition (optional)">
            {(props) => (
              <Select {...props} value={exhibitionId} onChange={(event) => setExhibitionId(event.target.value)}>
                <option value="">None</option>
                {workspace?.exhibition_id && !exhibitions.data.items.some((item) => item.id === workspace.exhibition_id) &&
                  <option value={workspace.exhibition_id}>Current exhibition</option>}
                {exhibitions.data.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </Select>
            )}
          </Field>
        )}
        <Field label="Member emails" help="Enter one active EMS account per line." className="md:col-span-2">
          {(props) => <Textarea {...props} name="members" defaultValue={workspace?.member_emails?.join("\n") ?? ""} />}
        </Field>
        {save.isError && (
          <p role="alert" className="text-sm text-danger md:col-span-2">
            {save.error instanceof ApiError
              ? Object.values(save.error.fields).join(" ") || save.error.message
              : "Could not save the workspace."}
          </p>
        )}
      </fieldset>
      <FormActions>
        <Button type="button" variant="secondary" disabled={save.isPending} onClick={close}>Cancel</Button>
        <Button type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save workspace"}</Button>
      </FormActions>
    </form>
  );
}
