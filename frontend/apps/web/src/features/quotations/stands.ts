import type { QuotationSettings } from "./queries";

/** Stand types by open sides (owner request 2026-12-07); RAW and SHELL are the older two. */
export const STANDS = [
  "RAW_ONE_SIDE", "RAW_TWO_SIDE", "RAW_THREE_SIDE", "RAW_ISLAND",
  "SHELL_ONE_SIDE", "SHELL_TWO_SIDE", "SHELL_THREE_SIDE", "SHELL_ISLAND",
] as const;
export type Stand = (typeof STANDS)[number];

const SIDES: Record<string, string> = { ONE_SIDE: "One Side Open", TWO_SIDE: "Two Side Open", THREE_SIDE: "Three Side Open", ISLAND: "Island" };

export const isShell = (stand: string) => stand.startsWith("SHELL");

/** The raw space with the same open sides: a percent discount is a share of its price. */
export const rawOf = (stand: string) => stand.replace(/^SHELL/, "RAW");

export function standLabel(stand: string): string {
  const [kind, ...rest] = stand.split("_");
  const base = kind === "SHELL" ? "Shell Scheme" : "Raw Space";
  const sides = SIDES[rest.join("_")];
  return sides ? `${base} ${sides}` : base;
}

/** A quotation made with an older type is revised as the two-side-open one, at that price. */
export const currentStand = (stand: string): Stand => ((STANDS as readonly string[]).includes(stand) ? (stand as Stand) : (`${stand}_TWO_SIDE` as Stand));

export interface TermTemplate {
  label: string;
  percent: string;
  due_on?: string | null;
}

/** The terms of the latest schedule started by the date, else the default ones. */
export function termsFor(s: Pick<QuotationSettings, "terms" | "term_schedules">, date: string): TermTemplate[] {
  const started = s.term_schedules.filter((x) => x.starts_on <= date).sort((a, b) => a.starts_on.localeCompare(b.starts_on));
  return started.length ? (started[started.length - 1]?.terms ?? s.terms) : s.terms;
}
