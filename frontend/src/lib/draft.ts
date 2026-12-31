import { canonicalAmount, formatAmount, formatQuantity } from "./amount";
import { isAmountField } from "./format";
import type { InvoiceDetail, LineItem } from "./types";

export const INVOICE_FIELDS = [
  "invoice_number",
  "invoice_date",
  "supplier_name",
  "customer_name",
  "currency",
  "subtotal",
  "tax",
  "discount",
  "shipping",
  "total",
] as const;
export type InvoiceField = (typeof INVOICE_FIELDS)[number];

export const LINE_FIELDS = ["description", "quantity", "unit_price", "amount"] as const;
export type LineField = (typeof LINE_FIELDS)[number];

export type DraftLine = { key: string } & Record<LineField, string>;

export type EditableField = InvoiceField | "line_items";

/** What the user sees in the form. Everything is text until it is saved. */
export interface Draft {
  fields: Record<InvoiceField, string>;
  lines: DraftLine[];
  /** Fields the user has checked and marked correct. They are sent even when unchanged. */
  confirmed: EditableField[];
  /** Keys of the issues that need no further action. */
  accepted: string[];
}

export type InvoicePatch = {
  version: number;
  line_items?: LineItem[];
  accepted_issues?: string[];
} & Partial<Record<InvoiceField, string | null>>;

export interface Conflict {
  field: EditableField;
  latest: string | null;
}

const LENGTH_LIMITS: Partial<Record<InvoiceField, number>> = {
  invoice_number: 128,
  supplier_name: 500,
  customer_name: 500,
};

let lineCounter = 0;

export function emptyLine(): DraftLine {
  lineCounter += 1;
  return { key: `line-${lineCounter}`, description: "", quantity: "", unit_price: "", amount: "" };
}

function acceptedKeys(invoice: InvoiceDetail): string[] {
  return invoice.issues.filter((issue) => issue.accepted).map((issue) => issue.key);
}

/** Keys that are in only one of the lists. */
function toggledKeys(left: string[], right: string[]): string[] {
  return [
    ...left.filter((key) => !right.includes(key)),
    ...right.filter((key) => !left.includes(key)),
  ];
}

export function toDraft(invoice: InvoiceDetail): Draft {
  const fields = Object.fromEntries(
    INVOICE_FIELDS.map((field) => {
      const value = invoice[field] ?? "";
      return [field, isAmountField(field) ? formatAmount(value, invoice.currency) : value];
    }),
  ) as Record<InvoiceField, string>;
  const lines = invoice.line_items.map((item) => ({
    ...emptyLine(),
    description: item.description ?? "",
    quantity: formatQuantity(item.quantity ?? ""),
    unit_price: formatAmount(item.unit_price ?? "", invoice.currency),
    amount: formatAmount(item.amount ?? "", invoice.currency),
  }));
  return { fields, lines, confirmed: [], accepted: acceptedKeys(invoice) };
}

function normalizeAmount(text: string): string | null {
  const trimmed = text.trim();
  return trimmed === "" ? null : (canonicalAmount(trimmed) ?? trimmed);
}

function normalizeField(field: InvoiceField, text: string): string | null {
  if (isAmountField(field)) return normalizeAmount(text);
  const trimmed = text.trim();
  if (trimmed === "") return null;
  return field === "currency" ? trimmed.toUpperCase() : trimmed;
}

function normalizeLine(line: Record<LineField, string>): LineItem {
  return {
    description: line.description.trim() || null,
    quantity: normalizeAmount(line.quantity),
    unit_price: normalizeAmount(line.unit_price),
    amount: normalizeAmount(line.amount),
  };
}

function isBlank(line: LineItem): boolean {
  return LINE_FIELDS.every((field) => line[field] === null);
}

function normalizeLines(lines: DraftLine[]): LineItem[] {
  return lines.map(normalizeLine).filter((line) => !isBlank(line));
}

function sameLines(left: LineItem[], right: LineItem[]): boolean {
  return (
    left.length === right.length &&
    left.every((line, index) => LINE_FIELDS.every((field) => line[field] === right[index]?.[field]))
  );
}

function normalizedInvoice(invoice: InvoiceDetail): {
  fields: Record<InvoiceField, string | null>;
  lines: LineItem[];
} {
  const draft = toDraft(invoice);
  const fields = Object.fromEntries(
    INVOICE_FIELDS.map((field) => [field, normalizeField(field, draft.fields[field])]),
  ) as Record<InvoiceField, string | null>;
  return { fields, lines: normalizeLines(draft.lines) };
}

/** Holds only what the user changed, confirmed or accepted, or null when there is nothing to save. */
export function buildPatch(base: InvoiceDetail, draft: Draft): InvoicePatch | null {
  const original = normalizedInvoice(base);
  const patch: InvoicePatch = { version: base.version };
  for (const field of INVOICE_FIELDS) {
    const value = normalizeField(field, draft.fields[field]);
    const changed = value !== original.fields[field];
    if (changed || draft.confirmed.includes(field)) patch[field] = value;
  }
  const lines = normalizeLines(draft.lines);
  if (!sameLines(lines, original.lines) || draft.confirmed.includes("line_items")) {
    patch.line_items = lines;
  }
  if (toggledKeys(acceptedKeys(base), draft.accepted).length > 0) {
    patch.accepted_issues = draft.accepted;
  }
  return Object.keys(patch).length > 1 ? patch : null;
}

/** Counts each issue on its own, although the patch carries them as one list. */
export function countChanges(base: InvoiceDetail, draft: Draft, patch: InvoicePatch): number {
  const edited = Object.keys(patch).filter((name) => !["version", "accepted_issues"].includes(name));
  return edited.length + toggledKeys(acceptedKeys(base), draft.accepted).length;
}

/** Keyed by field name, or `${line key}.${line field}` for line items. */
export function draftErrors(draft: Draft): Record<string, string> {
  const errors: Record<string, string> = {};
  const amountHint = "Enter a number such as 1250.00, with at most 4 decimals.";
  for (const field of INVOICE_FIELDS) {
    const text = draft.fields[field].trim();
    if (!text) continue;
    const limit = LENGTH_LIMITS[field];
    if (isAmountField(field) && canonicalAmount(text) === null) errors[field] = amountHint;
    else if (field === "currency" && !/^[A-Za-z]{3}$/.test(text)) {
      errors[field] = "Enter a 3-letter code such as USD.";
    } else if (limit && text.length > limit) errors[field] = `Use at most ${limit} characters.`;
  }
  for (const line of draft.lines) {
    for (const field of ["quantity", "unit_price", "amount"] as const) {
      const text = line[field].trim();
      if (text && canonicalAmount(text) === null) errors[`${line.key}.${field}`] = amountHint;
    }
  }
  return errors;
}

/**
 * Moves the user's edits from `base` onto `latest`. A value the user changed is kept even when
 * someone else changed it too; those are listed as conflicts. The rest comes from `latest`.
 * Accepted issues are merged one by one, and those that no longer exist are dropped.
 */
export function rebaseDraft(
  base: InvoiceDetail,
  draft: Draft,
  latest: InvoiceDetail,
): { draft: Draft; conflicts: Conflict[] } {
  const edits = buildPatch(base, { ...draft, confirmed: [] });
  const before = normalizedInvoice(base);
  const after = normalizedInvoice(latest);
  const next = toDraft(latest);
  const conflicts: Conflict[] = [];

  for (const field of INVOICE_FIELDS) {
    const theirs = after.fields[field];
    const untouched = theirs === before.fields[field];
    if (untouched && draft.confirmed.includes(field)) next.confirmed.push(field);
    if (!edits || !(field in edits)) continue;
    next.fields[field] = draft.fields[field];
    if (!untouched && theirs !== edits[field]) conflicts.push({ field, latest: theirs });
  }

  const linesUntouched = sameLines(after.lines, before.lines);
  if (linesUntouched && draft.confirmed.includes("line_items")) next.confirmed.push("line_items");
  if (edits?.line_items) {
    next.lines = draft.lines;
    if (!linesUntouched && !sameLines(after.lines, edits.line_items)) {
      const count = latest.line_items.length;
      conflicts.push({ field: "line_items", latest: `${count} ${count === 1 ? "line" : "lines"}` });
    }
  }

  const mine = toggledKeys(acceptedKeys(base), draft.accepted);
  next.accepted = latest.issues
    .filter(({ key, accepted }) => (mine.includes(key) ? draft.accepted.includes(key) : accepted))
    .map(({ key }) => key);
  return { draft: next, conflicts };
}
