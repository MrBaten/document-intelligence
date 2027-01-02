import { keepPreviousData, queryOptions } from "@tanstack/react-query";
import { ApiError, api, queryString } from "./api";
import type {
  Dashboard,
  DocumentRecord,
  DocumentStatus,
  InvoiceDetail,
  InvoiceSummary,
  Page,
  PageContent,
  ProcessingEvent,
  Reconciliation,
  ReviewNeighbours,
  SearchHit,
  User,
} from "./types";

export const PAGE_SIZE = 50;
const POLL_MS = 2000;

export function isActive(status: DocumentStatus): boolean {
  return status === "queued" || status === "processing";
}

/** How long to wait before asking again, or false once every document has settled. */
export function pollInterval(documents: DocumentRecord[] | undefined): number | false {
  return documents?.some((document) => isActive(document.status)) ? POLL_MS : false;
}

export function shouldRetry(failures: number, error: unknown): boolean {
  const refused = error instanceof ApiError && error.status >= 400 && error.status < 500;
  return !refused && failures < 2;
}

export const currentUser = queryOptions({
  queryKey: ["me"],
  queryFn: ({ signal }) => api<User>("/auth/me", { signal }),
  staleTime: 5 * 60_000,
});

export function documentList(filters: { status?: string; q?: string; offset?: number }) {
  return queryOptions({
    queryKey: ["documents", "list", filters],
    queryFn: ({ signal }) =>
      api<Page<DocumentRecord>>(
        `/documents${queryString({ ...filters, limit: PAGE_SIZE })}`,
        { signal },
      ),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => pollInterval(query.state.data?.items),
  });
}

export function documentDetail(id: string) {
  return queryOptions({
    queryKey: ["documents", "detail", id],
    queryFn: ({ signal }) => api<DocumentRecord>(`/documents/${id}`, { signal }),
    refetchInterval: (query) => pollInterval(query.state.data && [query.state.data]),
  });
}

export function documentHistory(id: string) {
  return queryOptions({
    queryKey: ["documents", "history", id],
    queryFn: ({ signal }) => api<ProcessingEvent[]>(`/documents/${id}/history`, { signal }),
  });
}

export function documentPage(id: string, page: number) {
  return queryOptions({
    queryKey: ["documents", "page", id, page],
    queryFn: ({ signal }) => api<PageContent>(`/documents/${id}/pages/${page}`, { signal }),
  });
}

/** Both settled states can be compared, and the API filters by one status at a time. */
export function finishedDocuments(q: string) {
  return queryOptions({
    queryKey: ["documents", "finished", q],
    queryFn: async ({ signal }) => {
      const pages = await Promise.all(
        ["completed", "needs_review"].map((status) =>
          api<Page<DocumentRecord>>(`/documents${queryString({ status, q, limit: 20 })}`, {
            signal,
          }),
        ),
      );
      return pages
        .flatMap((page) => page.items)
        .sort((a, b) => b.created_at.localeCompare(a.created_at));
    },
    placeholderData: keepPreviousData,
  });
}

export const FILTER_NAMES = [
  "supplier",
  "customer",
  "invoice_number",
  "currency",
  "date_from",
  "date_to",
  "total_min",
  "total_max",
] as const;
export type FilterName = (typeof FILTER_NAMES)[number];
export type InvoiceFilters = Partial<Record<FilterName, string>>;

export interface InvoiceListFilters extends InvoiceFilters {
  document_id?: string;
  needs_review?: string;
}

export function invoiceList(filters: InvoiceListFilters & { offset?: number }) {
  return queryOptions({
    queryKey: ["invoices", "list", filters],
    queryFn: ({ signal }) =>
      api<Page<InvoiceSummary>>(`/invoices${queryString({ ...filters, limit: PAGE_SIZE })}`, {
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}

export function invoiceDetail(id: string) {
  return queryOptions({
    queryKey: ["invoices", "detail", id],
    queryFn: ({ signal }) => api<InvoiceDetail>(`/invoices/${id}`, { signal }),
  });
}

/**
 * The invoices before and after this one in the review list. The answer is kept while the invoice
 * is open, because saving a correction can take it off the list.
 */
export function reviewNeighbours(id: string) {
  return queryOptions({
    queryKey: ["review-neighbours", id],
    queryFn: ({ signal }) => api<ReviewNeighbours>(`/invoices/${id}/neighbours`, { signal }),
    staleTime: Infinity,
    gcTime: 0,
  });
}

export function searchResults(
  query: InvoiceFilters & { q: string; mode: string; limit: number },
) {
  return queryOptions({
    queryKey: ["search", query],
    queryFn: ({ signal }) => api<SearchHit[]>(`/search${queryString({ ...query })}`, { signal }),
    enabled: query.q.trim() !== "",
    placeholderData: keepPreviousData,
  });
}

export function reconciliation(id: string) {
  return queryOptions({
    queryKey: ["reconciliations", id],
    queryFn: ({ signal }) => api<Reconciliation>(`/reconciliations/${id}`, { signal }),
  });
}

export const dashboard = queryOptions({
  queryKey: ["dashboard"],
  queryFn: ({ signal }) => api<Dashboard>("/dashboard", { signal }),
});
