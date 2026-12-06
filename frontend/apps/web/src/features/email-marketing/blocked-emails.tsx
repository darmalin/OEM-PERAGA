import { api, call, upload, type Schemas } from "@ems/api";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { formatDateTime } from "@/lib/format";
import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Input } from "@/ui/input";
import { Panel, PanelHeader } from "@/ui/page";
import { EmptyState, ErrorState, TableSkeleton } from "@/ui/states";

import { ActionError, params } from "./shared";

const path = "/api/v1/email-marketing/workspaces/{workspace_id}/blocked-emails";

export function BlockedEmails({ id, manage }: { id: string; manage: boolean }) {
  const cache = useQueryClient();
  const key = ["email-marketing", id, "blocked"];
  const [selected, setSelected] = useState<string | null>(null);
  const invalidate = () => cache.invalidateQueries({ queryKey: key });
  const list = useQuery({
    queryKey: key,
    queryFn: () => call(api.GET(path, { params: params(id) })),
  });
  const add = useMutation({
    mutationFn: (email: string) => call(api.POST(path, { params: params(id), body: { email } })),
    onSuccess: invalidate,
  });
  const incoming = useMutation({
    mutationFn: (file: FormData) => upload<Schemas["BlockedImportResult"]>(
      `/api/v1/email-marketing/workspaces/${id}/blocked-emails/import`, file,
    ),
    onSuccess: invalidate,
  });
  const remove = useMutation({
    mutationFn: (email: string) => call(api.DELETE(path, { params: { ...params(id), query: { email } } })),
    onSuccess: async () => {
      await invalidate();
      setSelected(null);
    },
  });
  return (
    <Panel>
      <PanelHeader title="Blocked email addresses" />
      {manage && (
        <div className="space-y-3 border-b border-line p-5">
          <div className="grid gap-4 lg:grid-cols-2">
            <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              const email = String(new FormData(form).get("email"));
              add.mutate(email, { onSuccess: () => form.reset() });
            }}>
              <Field label="Email to block">
                {(p) => <Input {...p} type="email" name="email" required disabled={add.isPending} />}
              </Field>
              <Button type="submit" disabled={add.isPending}>Add block</Button>
            </form>
            <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              incoming.mutate(new FormData(form), { onSuccess: () => form.reset() });
            }}>
              <Field label="Block list file" help="Excel (.xlsx) or CSV with an email column.">
                {(p) => <Input {...p} type="file" name="file" accept=".xlsx,.csv" required disabled={incoming.isPending} />}
              </Field>
              <Button type="submit" variant="secondary" disabled={incoming.isPending}>Import block list</Button>
            </form>
          </div>
          <ActionError error={add.error ?? incoming.error} />
          {incoming.data && (
            <div role="status" className="space-y-1 text-sm">
              <p>{incoming.data.added} added · {incoming.data.existing} already blocked · {incoming.data.duplicates} duplicate rows · {incoming.data.invalid} invalid</p>
              {incoming.data.issues.map((issue) => <p key={issue.row} className="text-muted">Row {issue.row}. {issue.message}</p>)}
            </div>
          )}
          {selected && (
            <div className="flex flex-wrap items-center gap-2 rounded-md border border-line p-3 text-sm">
              <span>Unblock {selected} for future campaigns?</span>
              <Button variant="secondary" disabled={remove.isPending} onClick={() => setSelected(null)}>Cancel</Button>
              <Button variant="danger" disabled={remove.isPending} onClick={() => remove.mutate(selected)}>Confirm unblock</Button>
              <ActionError error={remove.error} />
            </div>
          )}
        </div>
      )}
      {list.isPending ? <TableSkeleton rows={2} /> : list.isError ? <ErrorState error={list.error} onRetry={() => void list.refetch()} /> :
        !list.data.length ? <EmptyState title="No blocked email addresses." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead><tr>{["Email", "Name", "Source", "Blocked at", ...(manage ? ["Actions"] : [])].map((title) => <th scope="col" key={title} className="px-4 py-3">{title}</th>)}</tr></thead>
              <tbody>
                {list.data.map((row) => (
                  <tr key={row.email} className="border-t border-line">
                    <td className="px-4 py-3">{row.email}</td>
                    <td className="px-4 py-3">{row.name || "—"}</td>
                    <td className="px-4 py-3">{row.source}</td>
                    <td className="px-4 py-3">{formatDateTime(row.blocked_at)}</td>
                    {manage && <td className="px-4 py-3"><Button variant="secondary" disabled={remove.isPending}
                      aria-label={`Unblock ${row.email}`} onClick={() => { remove.reset(); setSelected(row.email); }}>Unblock</Button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </Panel>
  );
}
