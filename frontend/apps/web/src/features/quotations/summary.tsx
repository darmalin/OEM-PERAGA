import { formatDate, formatMoney } from "@/lib/format";
import { label } from "@/lib/labels";

import type { QuotationPreview } from "./queries";
import { isShell } from "./stands";

const num = (v: string | null | undefined) => (v == null ? "" : String(Number(v)));

/**
 * The calculation as the PDF prints it, line by line, so staff check the numbers before Create
 * and read the same lines afterwards (docs/EXHIBITOR_QUOTATIONS.md "Calculation").
 */
export function QuotationSummary({ q }: { q: QuotationPreview }) {
  const cur = q.currency;
  const m = (v: string) => formatMoney(v, cur);
  const discounted = q.discounts.length > 0;
  const byPercent = q.discounts.some((d) => d.percent != null);
  const rounding = Number(q.rounding_amount);
  const vat = Number(q.vat_rate) > 0;
  const pph = Number(q.pph_rate) > 0;
  // A package's width and length are of one booth; the area is of them all.
  const times = q.package_code && q.package_qty > 1 ? ` x ${String(q.package_qty)}` : "";
  const size = `${q.width_m && q.length_m ? `${num(q.width_m)} m x ${num(q.length_m)} m${times} = ` : ""}${num(q.area_sqm)} sqm${q.booth_code ? ` (booth ${q.booth_code})` : ""}`;
  const beforeRounding = String(Number(q.cost_amount) - rounding);
  const rows: [string, string, boolean?][] = [
    ...(q.title ? ([["Quotation name", q.title]] as [string, string][]) : []),
    ["Stand", label("stand_type", q.stand_type)],
    ...(q.package_code ? ([["Package", `${q.package_label ?? ""} x ${String(q.package_qty)}`]] as [string, string][]) : []),
    ["Total space booking", size],
    ...(Number(q.complimentary_sqm) > 0 ? ([["Complimentary space", `${num(q.complimentary_sqm)} sqm, charged ${num(q.charged_sqm)} sqm`]] as [string, string][]) : []),
    ...(q.package_code
      ? ([["Package cost", `${m(q.stand_rate)} x ${String(q.package_qty)}`]] as [string, string][])
      : ([[isShell(q.stand_type) ? "Shell scheme cost" : "Raw space cost", `${m(q.stand_rate)} /sqm`]] as [string, string][])),
    ...(!q.package_code && byPercent && isShell(q.stand_type) ? ([["Raw space cost", `${m(q.raw_rate)} /sqm`]] as [string, string][]) : []),
    ...q.discounts.map((d): [string, string] =>
      d.percent != null
        ? [
            `${d.label} ${num(d.percent)}%`,
            q.package_code
              ? `(${m(q.gross_amount)}) x ${num(d.percent)}% = ${m(d.amount)}`
              : `(${num(q.charged_sqm)} sqm x ${m(q.raw_rate)}) x ${num(d.percent)}% = ${m(d.amount)}`,
          ]
        : [d.label, m(d.amount)],
    ),
    ["Cost of participant", discounted ? `${m(q.gross_amount)} - ${m(q.discount_amount)} = ${m(beforeRounding)}` : q.package_code ? `${m(q.gross_amount)}` : `${num(q.charged_sqm)} sqm x ${m(q.stand_rate)} = ${m(beforeRounding)}`],
    ...(rounding ? ([["Rounding", `${rounding > 0 ? "+" : "-"} ${m(String(Math.abs(rounding)))} = ${m(q.cost_amount)}`]] as [string, string][]) : []),
    ...(vat
      ? ([["VAT", q.vat_manual ? `${m(q.vat_amount)} (typed in)` : `[${m(q.cost_amount)} x tax base ${q.vat_base_num}/${q.vat_base_den}] x ${num(q.vat_rate)}% = ${m(q.vat_amount)}`]] as [string, string][])
      : []),
    ...(pph ? ([["Less PPh", `${m(q.cost_amount)} x ${num(q.pph_rate)}% = ${m(q.pph_amount)}`]] as [string, string][]) : []),
    [vat || pph ? "Total after tax" : "Total", m(q.total_amount), true],
  ];
  return (
    <div className="flex flex-col gap-4 text-[13px]">
      <dl className="grid grid-cols-[minmax(0,140px)_minmax(0,1fr)] gap-x-4 gap-y-1.5 max-sm:grid-cols-1">
        {rows.map(([k, v, strong]) => (
          <div key={k} className="contents">
            <dt className="text-label max-sm:mt-1.5">{k}</dt>
            <dd className={strong ? "text-[15px] font-semibold tabular" : "tabular"}>{v}</dd>
          </div>
        ))}
      </dl>
      <table className="w-full text-[13px]">
        <caption className="sr-only">Terms of payment</caption>
        <thead>
          <tr className="border-b border-line text-left text-label">
            <th scope="col" className="py-1.5 pr-3 font-normal">Terms of Payment</th>
            <th scope="col" className="py-1.5 pr-3 text-right font-normal">%</th>
            <th scope="col" className="py-1.5 pr-3 text-right font-normal">{cur}</th>
            <th scope="col" className="py-1.5 font-normal">Date</th>
          </tr>
        </thead>
        <tbody>
          {q.terms.map((t, i) => (
            <tr key={`${i}-${t.label}`} className="border-b border-line last:border-0">
              <td className="py-1.5 pr-3">{t.label}</td>
              <td className="py-1.5 pr-3 text-right tabular">{num(t.percent)}%</td>
              <td className="py-1.5 pr-3 text-right tabular">{m(t.amount)}{t.fixed ? <span className="sr-only"> (fixed amount)</span> : null}</td>
              <td className="py-1.5 tabular">{t.due_on ? formatDate(t.due_on) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {q.includes ? <p className="text-label">Include: {q.includes}</p> : null}
      {q.notes ? <p className="whitespace-pre-line text-muted">{q.notes}</p> : null}
    </div>
  );
}
