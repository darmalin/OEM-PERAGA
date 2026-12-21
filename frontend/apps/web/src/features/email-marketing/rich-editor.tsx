import { api, call } from "@ems/api";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Textarea } from "@/ui/input";

import { ActionError, params } from "./shared";

const tags = new Set("p div br h1 h2 h3 h4 b strong i em u s ul ol li blockquote a img hr table tbody thead tr td th span".split(" "));

const styleProperties = new Set(
  ("color background-color font-family font-size font-weight font-style letter-spacing text-align text-decoration line-height white-space " +
    "padding padding-top padding-right padding-bottom padding-left margin border border-top border-right border-bottom border-left " +
    "border-collapse border-spacing border-radius border-top-left-radius border-top-right-radius border-bottom-left-radius border-bottom-right-radius " +
    "vertical-align width max-width height min-height table-layout display box-sizing direction word-wrap word-break").split(" "),
);

export function previewHtml(value: string) {
  const template = document.createElement("template");
  template.innerHTML = value;
  for (const element of template.content.querySelectorAll("*")) {
    if (element.namespaceURI !== "http://www.w3.org/1999/xhtml" || !tags.has(element.localName)) {
      element.remove();
      continue;
    }
    for (const attr of [...element.attributes]) {
      const basic = ["alt", "width", "height", "colspan", "rowspan"].includes(attr.name)
        || (["table", "td", "th"].includes(element.localName)
          && ["border", "cellpadding", "cellspacing", "align", "valign", "bgcolor", "role"].includes(attr.name))
        || (attr.name === "dir" && /^(ltr|rtl)$/.test(attr.value));
      const link = /^(https?):\/\/[^\s]+$/i.test(attr.value) && (
        (element.localName === "a" && attr.name === "href") || (element.localName === "img" && attr.name === "src")
      );
      if (attr.name === "style") {
        const declarations = attr.value.split(";").flatMap((declaration) => {
          const separator = declaration.indexOf(":");
          if (separator < 0) return [];
          const key = declaration.slice(0, separator).trim().toLowerCase();
          const value = declaration.slice(separator + 1).trim().replace(/\s+/g, " ");
          return styleProperties.has(key) && /^[a-z0-9#,.% '"-]{1,160}$/i.test(value) ? [`${key}:${value}`] : [];
        });
        if (declarations.length) {
          element.setAttribute("style", declarations.join(";"));
          continue;
        }
      }
      if (!basic && !link) element.removeAttribute(attr.name);
    }
  }
  return template.innerHTML;
}

function askUrl(label: string) {
  const value = window.prompt(label)?.trim();
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch {
    // Show the same error for invalid URLs and unsupported protocols.
  }
  window.alert("Enter a valid HTTP or HTTPS URL.");
  return null;
}

export function RichEditor({ id, value, onChange, disabled }: {
  id: string; value: string; onChange: (value: string) => void; disabled: boolean;
}) {
  const editor = useRef<HTMLDivElement>(null);
  const [source, setSource] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [safe, setSafe] = useState(value);
  useEffect(() => {
    if (editor.current) editor.current.innerHTML = previewHtml(safe);
  }, [safe, source]);

  async function switchMode() {
    if (!source) {
      setSource(true);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await call(api.POST("/api/v1/email-marketing/workspaces/{workspace_id}/template-html", {
        params: params(id), body: { html: value },
      }));
      setSafe(result.html);
      onChange(result.html);
      setSource(false);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  function command(name: string, argument?: string) {
    if (!editor.current) return;
    editor.current.focus();
    document.execCommand(name, false, argument);
    onChange(editor.current.innerHTML);
  }

  function insertImage() {
    const src = askUrl("Image URL");
    if (!src) return;
    const picture = document.createElement("img");
    picture.src = src;
    picture.alt = window.prompt("Image description") ?? "";
    const href = askUrl("Optional destination URL when the image is clicked");
    if (href) {
      const link = document.createElement("a");
      link.href = href;
      link.append(picture);
      command("insertHTML", link.outerHTML);
    } else {
      command("insertHTML", picture.outerHTML);
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="secondary" disabled={busy || disabled} onClick={() => void switchMode()}>{source ? "Visual editor" : "HTML source"}</Button>
        {!source && (
          <>
            {([["Bold", "bold"], ["Italic", "italic"], ["Underline", "underline"], ["Bullets", "insertUnorderedList"]] as const).map(([label, action]) => (
              <Button key={action} type="button" variant="secondary" disabled={disabled} onMouseDown={(e) => e.preventDefault()} onClick={() => command(action)}>{label}</Button>
            ))}
            <Button type="button" variant="secondary" disabled={disabled} onMouseDown={(e) => e.preventDefault()} onClick={() => {
              const url = askUrl("Link destination URL");
              if (!url) return;
              if (window.getSelection()?.isCollapsed) {
                const link = document.createElement("a");
                link.href = url;
                link.textContent = window.prompt("Link text", url) || url;
                command("insertHTML", link.outerHTML);
              } else {
                command("createLink", url);
              }
            }}>Text link</Button>
            <Button type="button" variant="secondary" disabled={disabled} onMouseDown={(e) => e.preventDefault()} onClick={insertImage}>Insert image</Button>
          </>
        )}
      </div>
      {source ? (
        <Field label="Email HTML">{(p) => <Textarea {...p} className="min-h-52 font-mono" disabled={busy || disabled} value={value} onChange={(e) => onChange(e.target.value)} />}</Field>
      ) : (
        <div ref={editor} role="textbox" tabIndex={disabled || busy ? -1 : 0} aria-label="Email content" aria-multiline="true" contentEditable={!busy && !disabled}
          className="min-h-52 max-w-full overflow-x-auto rounded-lg border border-line bg-white p-4 break-words text-black [&_a]:text-blue-700 [&_a]:underline [&_img]:max-w-full [&_li]:ml-5 [&_ul]:list-disc"
          onInput={(event) => onChange(event.currentTarget.innerHTML)}
          onPaste={(event) => {
            event.preventDefault();
            command("insertText", event.clipboardData.getData("text/plain"));
          }}
          onDrop={(event) => event.preventDefault()}
        />
      )}
      <p className="text-sm text-muted">Use {"{NAME}"} and {"{email}"} for recipient details.</p>
      <ActionError error={error} />
    </div>
  );
}
