import Link from "next/link";
import { Empty, Pagination, Tag } from "@/components/ui";
import { formatAmount, subtractAmounts } from "@/lib/amount";
import { RESULT_LABELS, fieldLabel, formatFieldValue, isAmountField } from "@/lib/format";
import type {
  FieldDifference,
  InvoiceSummary,
  ReconciliationItem,
  ReconciliationResult,
} from "@/lib/types";

const ROWS = 100;
const INVOICE_CELL = "font-normal! wrap-anywhere whitespace-normal! text-ink!";
/** Rows that need attention come first. */
const ORDER: ReconciliationResult[] = ["mismatched", "missing_left", "missing_right", "matched"];
const TONES = {
  mismatched: "bad",
  missing_left: "warn",
  missing_right: "warn",
  matched: "ok",
} as const;

export function ComparisonResults({
  items,
  counts,
  result,
  offset,
  onResult,
  onOffset,
}: {
  items: ReconciliationItem[];
  counts: Partial<Record<ReconciliationResult, number>>;
  result: ReconciliationResult | null;
  offset: number;
  onResult: (result: ReconciliationResult | null) => void;
  onOffset: (offset: number) => void;
}) {
  const shown = items
    .filter((item) => result === null || item.result === result)
    .sort((a, b) => ORDER.indexOf(a.result) - ORDER.indexOf(b.result));
  const choices = [
    { value: null, label: "All", count: items.length },
    ...ORDER.map((value) => ({ value, label: RESULT_LABELS[value], count: counts[value] ?? 0 })),
  ];

  return (
    <section aria-label="Compared invoices" className="border border-line bg-surface">
      <div
        role="group"
        aria-label="Show"
        className="grid grid-cols-2 border-b border-line sm:flex sm:flex-wrap"
      >
        {choices.map(({ value, label, count }) => (
          <button
            key={label}
            type="button"
            aria-pressed={result === value}
            className={`border-b-2 px-3 py-2 text-left -outline-offset-2 sm:min-w-32 ${
              result === value ? "border-ink" : "border-transparent hover:border-line"
            }`}
            onClick={() => onResult(value)}
          >
            <span className="block text-lg/6 font-semibold tabular-nums">{count}</span>{" "}
            <span className="block text-muted">{label}</span>
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <Empty>
          {result === null
            ? "Neither document contains invoices."
            : "No invoices have this result."}
        </Empty>
      ) : (
        <div className="relative overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col" className="max-sm:hidden">
                  Invoice
                </th>
                <th scope="col">Field</th>
                <th scope="col" className="number">
                  Left
                </th>
                <th scope="col" className="number">
                  Right
                </th>
                <th scope="col" className="number max-md:hidden">
                  Difference
                </th>
              </tr>
            </thead>
            {shown.slice(offset, offset + ROWS).map((item, index) => (
              <ItemRows key={item.left?.id ?? item.right?.id ?? index} item={item} />
            ))}
          </table>
        </div>
      )}
      <Pagination offset={offset} limit={ROWS} total={shown.length} onChange={onOffset} />
    </section>
  );
}

function ItemRows({ item }: { item: ReconciliationItem }) {
  const { result, left, right, differences } = item;
  const changed = Object.entries(differences);
  const total: [string, FieldDifference] = [
    "total",
    { left: left?.total ?? null, right: right?.total ?? null },
  ];
  const rows = result === "mismatched" && changed.length > 0 ? changed : [total];
  const currency = (left ?? right)?.currency ?? null;

  return (
    <tbody>
      <tr className="sm:hidden">
        <th scope="rowgroup" colSpan={3} className={INVOICE_CELL}>
          <InvoiceHeading item={item} />
        </th>
      </tr>
      {rows.map(([field, values], index) => (
        <tr key={field} className={index > 0 ? "border-t-0!" : "max-sm:border-t-0!"}>
          {index === 0 && (
            <th
              scope="rowgroup"
              rowSpan={rows.length}
              className={`${INVOICE_CELL} w-[45%] max-sm:hidden`}
            >
              <InvoiceHeading item={item} />
            </th>
          )}
          <td>{fieldLabel(field)}</td>
          <Side field={field} value={values.left} invoice={left} differs={result === "mismatched"} />
          <Side
            field={field}
            value={values.right}
            invoice={right}
            differs={result === "mismatched"}
          />
          <td className="number max-md:hidden">
            {result === "mismatched" && (
              <Difference field={field} values={values} currency={currency} />
            )}
          </td>
        </tr>
      ))}
    </tbody>
  );
}

function InvoiceHeading({ item }: { item: ReconciliationItem }) {
  const { result, matched_by } = item;
  const invoice = item.left ?? item.right;
  const match = matched_by && `matched by ${matched_by.replace(/[_+]+/g, " ")}`;
  return (
    <>
      <span className="flex flex-wrap items-center gap-x-3 gap-y-0.5">
        {invoice && (
          <Link className="link font-medium" href={`/invoices/${invoice.id}`}>
            {invoice.invoice_number ?? "No number"}
          </Link>
        )}
        <Tag tone={TONES[result]}>{RESULT_LABELS[result]}</Tag>
      </span>
      <span className="block text-muted">
        {[invoice?.supplier_name, match].filter(Boolean).join(", ")}
      </span>
    </>
  );
}

function Side({
  field,
  value,
  invoice,
  differs,
}: {
  field: string;
  value: string | null;
  invoice: InvoiceSummary | null;
  differs: boolean;
}) {
  if (!invoice) {
    return <td className="text-right text-muted">Not found</td>;
  }
  const text = value === null || value === "" ? "Empty" : formatFieldValue(field, value, invoice.currency);
  const currency = isAmountField(field) && value && invoice.currency;
  return (
    <td className="text-right tabular-nums">
      {currency && <span className="text-muted max-sm:hidden">{currency} </span>}
      <Link
        className={`link ${differs ? "font-semibold" : ""} ${
          isAmountField(field) || field === "invoice_date" ? "whitespace-nowrap" : "wrap-break-word"
        }`}
        href={`/invoices/${invoice.id}`}
      >
        {text}
      </Link>
    </td>
  );
}

function Difference({
  field,
  values,
  currency,
}: {
  field: string;
  values: FieldDifference;
  currency: string | null;
}) {
  if (!isAmountField(field) || values.left === null || values.right === null) return null;
  const difference = subtractAmounts(values.right, values.left);
  if (difference === null) return null;
  return `${difference.startsWith("-") ? "" : "+"}${formatAmount(difference, currency)}`;
}
