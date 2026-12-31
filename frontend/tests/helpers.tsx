import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { vi } from "vitest";
import { Providers } from "@/components/providers";
import type { DocumentRecord, InvoiceDetail, Issue } from "@/lib/types";

export function makeDocument(changes: Partial<DocumentRecord> = {}): DocumentRecord {
  return {
    id: "doc-1",
    filename: "april.pdf",
    file_type: "pdf",
    size_bytes: 2048,
    status: "completed",
    stage: "index",
    pages_total: 3,
    pages_done: 3,
    failed_invoices: 0,
    error_code: null,
    error_message: null,
    attempt: 1,
    created_at: "2026-04-03T10:00:00+00:00",
    started_at: null,
    finished_at: null,
    ...changes,
  };
}

export function makeInvoice(changes: Partial<InvoiceDetail> = {}): InvoiceDetail {
  return {
    id: "inv-1",
    document_id: "doc-1",
    position: 1,
    page_start: 1,
    page_end: 2,
    invoice_number: "A-100",
    invoice_date: "2026-04-03",
    supplier_name: "Hartwell Paper",
    customer_name: "Northgate Foods",
    currency: "GBP",
    subtotal: "1200",
    tax: "240.5",
    discount: null,
    shipping: null,
    total: "1440.5",
    needs_review: true,
    version: 3,
    model: null,
    corrected_fields: [],
    line_items: [
      { description: "Boxes", quantity: "10", unit_price: "100", amount: "1000" },
      { description: "Tape", quantity: "4", unit_price: "50", amount: "200" },
    ],
    issues: [],
    corrections: [],
    sources: {
      total: { evidence: "TOTAL DUE 1,440.50", page: 2, confidence: 0.94, grounded: true },
    },
    ...changes,
  };
}

export function makeIssue(changes: Partial<Issue> = {}): Issue {
  return {
    key: "total_mismatch:1",
    code: "total_mismatch",
    severity: "error",
    field: "total",
    message: "The parts do not equal the total.",
    expected: "1440.5",
    actual: "1450",
    accepted: false,
    ...changes,
  };
}

type Reply = { status?: number; body?: unknown };
type Handler = (request: { method: string; url: URL; body: unknown }) => Reply;

/** Replaces fetch. Returns the list of requests made, in order. */
export function stubApi(handler: Handler) {
  const requests: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, "http://localhost");
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    requests.push({ method, path: url.pathname + url.search, body });
    const reply = handler({ method, url, body });
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
      status: reply.status ?? 200,
    });
  });
  return requests;
}

export function renderPage(page: ReactNode) {
  return render(<Providers>{page}</Providers>);
}
