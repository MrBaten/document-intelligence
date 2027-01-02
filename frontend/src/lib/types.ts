export type DocumentStatus = "queued" | "processing" | "completed" | "needs_review" | "failed";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface User {
  id: string;
  email: string;
}

export interface DocumentRecord {
  id: string;
  filename: string;
  file_type: string;
  size_bytes: number;
  status: DocumentStatus;
  stage: string | null;
  pages_total: number;
  pages_done: number;
  failed_invoices: number;
  error_code: string | null;
  error_message: string | null;
  attempt: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RejectedFile {
  filename: string;
  code: string;
  message: string;
}

export interface UploadResult {
  accepted: DocumentRecord[];
  rejected: RejectedFile[];
}

export interface PageContent {
  page_number: number;
  sheet_name: string | null;
  method: string;
  text: string;
  confidence: number | null;
  needs_vision: boolean;
  error: string | null;
}

export interface ProcessingEvent {
  attempt: number;
  stage: string;
  status: string;
  message: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface LineItem {
  description: string | null;
  quantity: string | null;
  unit_price: string | null;
  amount: string | null;
}

export interface Issue {
  key: string;
  code: string;
  severity: "error" | "warning";
  field: string | null;
  message: string;
  expected: string | null;
  actual: string | null;
  accepted: boolean;
}

export interface Correction {
  field: string;
  old_value: string | null;
  new_value: string | null;
  created_at: string;
}

export interface InvoiceSummary {
  id: string;
  document_id: string;
  position: number;
  page_start: number;
  page_end: number;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  currency: string | null;
  subtotal: string | null;
  tax: string | null;
  discount: string | null;
  shipping: string | null;
  total: string | null;
  needs_review: boolean;
}

export interface ReviewNeighbours {
  previous: string | null;
  next: string | null;
  /** Counted from 1; null when the invoice does not need review. */
  position: number | null;
  total: number;
}

export interface FieldSource {
  evidence: string | null;
  page: number | null;
  confidence: number;
  grounded: boolean;
}

export interface InvoiceDetail extends InvoiceSummary {
  version: number;
  model: string | null;
  corrected_fields: string[];
  line_items: LineItem[];
  issues: Issue[];
  corrections: Correction[];
  sources: Record<string, FieldSource>;
}

export type SearchMode = "keyword" | "semantic" | "hybrid";

export interface SearchHit {
  invoice: InvoiceSummary | null;
  document_id: string;
  filename: string;
  page_number: number;
  snippet: string;
  score: number;
}

export type ReconciliationResult = "matched" | "mismatched" | "missing_left" | "missing_right";

export interface FieldDifference {
  left: string | null;
  right: string | null;
}

export interface ReconciliationItem {
  result: ReconciliationResult;
  matched_by: string | null;
  /** The invoices as they were when the comparison was made. */
  left: InvoiceSummary | null;
  right: InvoiceSummary | null;
  left_available: boolean;
  right_available: boolean;
  differences: Record<string, FieldDifference>;
  /** Fields that are missing on one or both sides. */
  not_compared: string[];
}

export interface Reconciliation {
  id: string;
  left_document: DocumentRecord;
  right_document: DocumentRecord;
  created_at: string;
  counts: Partial<Record<ReconciliationResult, number>>;
  items: ReconciliationItem[];
}

export interface TotalRow {
  label: string;
  total: string;
  invoices: number;
}

export interface CurrencyTotals {
  currency: string;
  total: string;
  invoices: number;
  /** Highest first. */
  suppliers: TotalRow[];
  /** Labels are YYYY-MM, oldest first. Months without invoices are left out. */
  months: TotalRow[];
}

export interface Dashboard {
  documents: Record<DocumentStatus, number>;
  invoices: number;
  needs_review: number;
  /** Stored invoices that repeat another one. They are left out of the amounts. */
  copies: number;
  /** Invoices that are in no amount because their total or currency is missing. */
  without_amount: number;
  ai_cost_usd: string;
  /** The currency with the most invoices first. */
  currencies: CurrencyTotals[];
  issues: { code: string; severity: Issue["severity"]; invoices: number }[];
}

export interface AnswerRow {
  /** Null when the answer is one figure for all invoices. */
  label: string | null;
  value: string;
  invoices: number;
}

/** The answer in one currency. Amounts in different currencies cannot be compared. */
export interface AnswerPart {
  /** Null when the answer does not depend on the currency. */
  currency: string | null;
  /** In the order asked for. Empty for a list. */
  rows: AnswerRow[];
  /** Invoices behind the answer, at most 50 of them. */
  invoices: InvoiceSummary[];
  total_invoices: number;
  needs_review: number;
  copies: number;
}

export interface Answer {
  /** False when the question cannot be answered from the stored fields. */
  answered: boolean;
  kind: "list" | "count" | "amount";
  /** What was looked up, in words. */
  understood: string[];
  /** The currency with the most invoices first. */
  parts: AnswerPart[];
  /** Invoices that match but lack the amount or the currency. */
  without_amount: number;
}
