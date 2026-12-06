import { downloadFile, upload, type Schemas } from "@ems/api";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Input, Select } from "@/ui/input";
import { Panel, PanelHeader } from "@/ui/page";

import { ActionError } from "./shared";

export function LeadFiles({ id, groups, manage, refreshed }: {
  id: string;
  groups: Schemas["GroupOut"][];
  manage: boolean;
  refreshed: () => Promise<unknown>;
}) {
  const [exportGroup, setExportGroup] = useState("");
  const path = `/api/v1/email-marketing/workspaces/${id}/leads`;
  const importing = useMutation({
    mutationFn: (form: FormData) => upload<Schemas["LeadImportResult"]>(`${path}/import`, form),
    onSuccess: refreshed,
  });
  const exporting = useMutation({
    mutationFn: () => downloadFile(`${path}/export${exportGroup ? `?group_id=${encodeURIComponent(exportGroup)}` : ""}`, "email-marketing-leads.csv"),
  });
  const result = importing.data;
  const issues = result?.issues ?? [];
  return (
    <Panel>
      <PanelHeader title="Import and export contacts" />
      <div className="grid gap-5 p-5 lg:grid-cols-2">
        {manage && (
          <form className="space-y-3" onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const fields = new FormData(form);
            if (!fields.get("group_id")) fields.delete("group_id");
            importing.mutate(fields, { onSuccess: () => form.reset() });
          }}>
            <Field label="Contact file" help="CSV or Excel (.xlsx), up to 5,000 rows and 2 MB. Use the email and optional name column.">
              {(p) => <Input {...p} name="file" type="file" accept=".csv,.xlsx" required disabled={importing.isPending} />}
            </Field>
            <Field label="Add imported contacts to group">
              {(p) => <Select {...p} name="group_id" disabled={importing.isPending}>
                <option value="">No group</option>
                {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
              </Select>}
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="opted_in" value="true" disabled={importing.isPending} />
              New contacts in this file have agreed to receive marketing email.
            </label>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={importing.isPending}>Import contacts</Button>
              <Button variant="secondary" asChild>
                <a href="data:text/csv;charset=utf-8,email%2Cname%0D%0A" download="email-marketing-import-template.csv">Download CSV template</a>
              </Button>
            </div>
            <ActionError error={importing.error} />
            {result && (
              <div role="status" className="space-y-1 text-sm">
                <p>{result.created} new · {result.existing} existing · {result.duplicates} duplicate rows · {result.invalid} invalid · {result.added_to_group} added to group</p>
                {issues.length > 0 && (
                  <ul className="list-inside list-disc text-muted">
                    {issues.map((issue) => <li key={issue.row}>Row {issue.row}. {issue.message}</li>)}
                  </ul>
                )}
              </div>
            )}
          </form>
        )}
        <div className="space-y-3">
          <Field label="Group to export">
            {(p) => <Select {...p} value={exportGroup} onChange={(event) => setExportGroup(event.target.value)}>
              <option value="">All contacts</option>
              {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
            </Select>}
          </Field>
          <Button variant="secondary" disabled={exporting.isPending} onClick={() => exporting.mutate()}>Export contacts CSV</Button>
          <ActionError error={exporting.error} />
        </div>
      </div>
    </Panel>
  );
}
