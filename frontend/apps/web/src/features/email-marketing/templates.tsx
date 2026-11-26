import { api, call, type Schemas } from "@ems/api";
import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Bold, Italic, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Input, Select, Textarea } from "@/ui/input";
import { FormActions, Panel, PanelHeader } from "@/ui/page";
import { EmptyState, ErrorState, TableSkeleton } from "@/ui/states";

import { ActionError, params } from "./shared";

const path = "/api/v1/email-marketing/workspaces/{workspace_id}/templates";
type Template = Schemas["TemplateOut"];
type Block = Schemas["TemplateBlock"];
type Kind = NonNullable<Block["kind"]>;
const types: [Kind, string][] = [
  ["paragraph", "Paragraph"], ["heading", "Heading"], ["button", "Button"], ["image", "Image"], ["divider", "Divider"],
];
const newBlock = (kind: Kind = "paragraph"): Block => ({
  kind, text: "", align: "left", color: "#222222", italic: false, size: kind === "heading" ? 28 : 16, bold: kind === "heading",
});
function artworkPath(src: string) {
  const url = new URL(src);
  return /^\/email-marketing\/visitor-edm\/\d{2}-\d{2}\.png$/.test(url.pathname)
    ? url.pathname : src;
}

function ArtworkPreview({ cells }: { cells: NonNullable<Block["cells"]> }) {
  return (
    <div className="flex">
      {cells.map((cell) => {
        const picture = <img className="block w-full" src={artworkPath(cell.src)} alt={cell.alt ?? ""} />;
        return (
          <div key={cell.src} style={{ flex: cell.width }} className="min-w-0">
            {cell.href ? <a href={cell.href} target="_blank" rel="noreferrer">{picture}</a> : picture}
          </div>
        );
      })}
    </div>
  );
}

export const templatesQuery = (id: string) => queryOptions({
  queryKey: ["email-marketing", id, "templates"],
  queryFn: () => call(api.GET(path, { params: params(id) })),
});

export function Templates({ id, manage }: { id: string; manage: boolean }) {
  const query = useQuery(templatesQuery(id));
  const [selected, setSelected] = useState<Template | "new" | null>(null);
  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader title="Saved templates" actions={manage && <Button onClick={() => setSelected("new")}>New template</Button>} />
        {query.isPending ? <TableSkeleton rows={3} /> : query.isError ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> :
          query.data.length ? (
            <ul className="divide-y divide-line">
              {query.data.map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-3 px-5 py-3">
                  <div><div className="font-medium">{item.name}</div><div className="text-sm text-muted">{item.subject}</div></div>
                  <Button variant="secondary" onClick={() => setSelected(item)}>{manage ? "Edit" : "View"}</Button>
                </li>
              ))}
            </ul>
          ) : <EmptyState title="No email templates yet." />}
      </Panel>
      {selected && <TemplateEditor key={selected === "new" ? "new" : selected.id} id={id}
        template={selected === "new" ? undefined : selected} manage={manage} close={() => setSelected(null)} />}
    </div>
  );
}

function TemplateEditor({ id, template, manage, close }: { id: string; template?: Template; manage: boolean; close: () => void }) {
  const cache = useQueryClient();
  const [blocks, setBlocks] = useState<Block[]>(template?.blocks ?? [newBlock()]);
  const [selected, select] = useState(0);
  const active = blocks[selected]!;
  const save = useMutation({
    mutationFn: (body: Schemas["TemplateIn"]) => template
      ? call(api.PUT("/api/v1/email-marketing/workspaces/{workspace_id}/templates/{template_id}", {
        params: { path: { workspace_id: id, template_id: template.id } }, body,
      }))
      : call(api.POST(path, { params: params(id), body })),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: templatesQuery(id).queryKey });
      close();
    },
  });

  function patch(change: Partial<Block>) {
    setBlocks((items) => items.map((block, index) => index === selected ? { ...block, ...change } : block));
  }

  function move(delta: number) {
    const target = selected + delta;
    if (target < 0 || target >= blocks.length) return;
    const updated = [...blocks];
    [updated[selected], updated[target]] = [updated[target]!, updated[selected]!];
    setBlocks(updated);
    select(target);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    save.mutate({ name: String(fields.get("name")), subject: String(fields.get("subject")), blocks });
  }

  return (
    <Panel>
      <PanelHeader title={template ? template.name : "Design email template"} />
      <form onSubmit={submit}>
        <fieldset disabled={save.isPending || !manage} className="grid gap-4 p-5 md:grid-cols-2">
          <Field label="Template name" required>{(p) => <Input {...p} name="name" defaultValue={template?.name} required maxLength={160} />}</Field>
          <Field label="Email subject" required>{(p) => <Input {...p} name="subject" defaultValue={template?.subject} required maxLength={300} />}</Field>
        </fieldset>
        <div className="grid gap-5 border-t border-line p-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <fieldset disabled={save.isPending || !manage} className="min-w-0 space-y-4">
            <div className="flex flex-wrap gap-2">
              {types.map(([kind, label]) => (
                <Button key={kind} type="button" variant="secondary" disabled={blocks.length >= 50} onClick={() => {
                  setBlocks([...blocks, newBlock(kind)]);
                  select(blocks.length);
                }}>+ {label}</Button>
              ))}
            </div>
            <Field label="Content block">
              {(p) => <Select {...p} value={selected} onChange={(event) => select(Number(event.target.value))}>
                {blocks.map((block, index) => <option key={index} value={index}>{index + 1}. {types.find(([kind]) => kind === block.kind)?.[1] ?? "PDF artwork"}</option>)}
              </Select>}
            </Field>
            {active.kind === "artwork" ? <p className="text-sm text-muted">This artwork row keeps the original PDF layout and links.</p> : <>
            <div className="flex flex-wrap items-end gap-2" aria-label="Formatting">
              <Button type="button" variant="secondary" aria-label="Bold" aria-pressed={active.bold ?? false} onClick={() => patch({ bold: !active.bold })}><Bold aria-hidden /></Button>
              <Button type="button" variant="secondary" aria-label="Italic" aria-pressed={active.italic ?? false} onClick={() => patch({ italic: !active.italic })}><Italic aria-hidden /></Button>
              <Field label="Size" className="w-20">{(p) => <Input {...p} type="number" min={12} max={56} value={active.size ?? 16} onChange={(e) => patch({ size: e.target.valueAsNumber || 16 })} />}</Field>
              <Field label="Color" className="w-16">{(p) => <Input {...p} type="color" value={active.color ?? "#222222"} onChange={(e) => patch({ color: e.target.value })} />}</Field>
              <Field label="Align" className="min-w-24">{(p) => <Select {...p} value={active.align ?? "left"} onChange={(e) => patch({ align: e.target.value as Block["align"] })}>
                <option value="left">Left</option><option value="center">Center</option><option value="right">Right</option>
              </Select>}</Field>
            </div>
            {active.kind !== "divider" && <Field label={active.kind === "image" ? "Image description" : "Text"}>
              {(p) => <Textarea {...p} value={active.text ?? ""} maxLength={4000} onChange={(e) => patch({ text: e.target.value })} />}
            </Field>}
            {(active.kind === "image" || active.kind === "button") && <Field label={active.kind === "image" ? "Image URL" : "Button URL"} required>
              {(p) => <Input {...p} type="url" required value={active.url ?? ""} onChange={(e) => patch({ url: e.target.value })} />}
            </Field>}
            </>}
            <div className="flex gap-2">
              <Button type="button" variant="secondary" aria-label="Move block up" disabled={selected === 0} onClick={() => move(-1)}><ArrowUp aria-hidden /></Button>
              <Button type="button" variant="secondary" aria-label="Move block down" disabled={selected === blocks.length - 1} onClick={() => move(1)}><ArrowDown aria-hidden /></Button>
              <Button type="button" variant="secondary" aria-label="Remove block" disabled={blocks.length === 1} onClick={() => {
                setBlocks(blocks.filter((_, i) => i !== selected));
                select(Math.max(0, selected - 1));
              }}><Trash2 aria-hidden /></Button>
            </div>
          </fieldset>
          <section aria-label="Email preview" className="min-w-0 rounded-lg border border-line bg-subtle p-4">
            <h2 className="mb-3 text-sm font-medium">Email preview</h2>
            <div className={blocks.some((block) => block.kind === "artwork") ? "bg-white text-[#222222]" : "space-y-3 rounded bg-white p-4 break-words text-[#222222]"}>
              {blocks.map((block, index) => block.kind === "artwork" && block.cells ? (
                <ArtworkPreview key={index} cells={block.cells} />
              ) : (
                <div key={index} style={{
                  color: block.color, fontSize: block.size ?? 16, textAlign: block.align,
                  fontWeight: block.bold ? 700 : 400, fontStyle: block.italic ? "italic" : "normal",
                }} className="whitespace-pre-wrap">
                  {block.kind === "divider" ? <hr /> : block.kind === "button" ?
                    <span className="inline-block rounded bg-blue-700 px-4 py-2 text-white">{block.text || "Button"}</span> :
                    block.kind === "image" ? <span className="block rounded border border-dashed p-4">{block.text || "Image"}</span> :
                    block.text || (block.kind === "heading" ? "Heading" : "Paragraph")}
                </div>
              ))}
              {!blocks.some((block) => block.cells?.some((cell) => cell.unsubscribe)) && <p className="text-xs underline">Unsubscribe</p>}
            </div>
          </section>
        </div>
        <div className="px-5"><ActionError error={save.error} /></div>
        <FormActions>
          <Button type="button" variant="secondary" disabled={save.isPending} onClick={close}>{manage ? "Cancel" : "Close"}</Button>
          {manage && <Button type="submit" disabled={save.isPending}>Save template</Button>}
        </FormActions>
      </form>
    </Panel>
  );
}
