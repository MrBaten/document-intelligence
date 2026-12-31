import { formatAmount } from "./amount";
import { formatDate } from "./dates";
import type { DocumentStatus, ReconciliationResult } from "./types";

export const AMOUNT_FIELDS = ["subtotal", "tax", "discount", "shipping", "total"] as const;

const FIELD_LABELS: Record<string, string> = {
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  supplier_name: "Supplier",
  customer_name: "Customer",
  currency: "Currency",
  subtotal: "Subtotal",
  tax: "Tax",
  discount: "Discount",
  shipping: "Shipping",
  total: "Total",
  line_items: "Line items",
};

export const STATUS_LABELS: Record<DocumentStatus, string> = {
  queued: "Queued",
  processing: "Processing",
  completed: "Completed",
  needs_review: "Needs review",
  failed: "Failed",
};

export const RESULT_LABELS: Record<ReconciliationResult, string> = {
  mismatched: "Mismatched",
  missing_left: "Missing in left",
  missing_right: "Missing in right",
  matched: "Matched",
};

const STAGE_LABELS: Record<string, string> = {
  read: "Read pages",
  extract: "Extract invoices",
  validate: "Check totals",
  index: "Index for search",
};

function sentenceCase(name: string): string {
  const words = name.replace(/[_.]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function fieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? sentenceCase(field);
}

export function stageLabel(stage: string): string {
  return STAGE_LABELS[stage] ?? sentenceCase(stage);
}

export { sentenceCase };

export function isAmountField(field: string): boolean {
  return (AMOUNT_FIELDS as readonly string[]).includes(field);
}

export function formatFieldValue(
  field: string,
  value: string,
  currency: string | null = null,
): string {
  if (isAmountField(field)) return formatAmount(value, currency);
  if (field === "invoice_date") return formatDate(value);
  return value;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatPercent(fraction: number): string {
  return `${Math.round(fraction * 100)}%`;
}

export function pageRange(start: number, end: number): string {
  return start === end ? String(start) : `${start}–${end}`;
}
