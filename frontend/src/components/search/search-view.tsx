"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { FilterForm, noFilters, readFilters } from "@/components/invoices/filter-form";
import { Highlighted } from "@/components/source-viewer";
import { Button, Empty, LoadError, Loading, PageHeading, Tag } from "@/components/ui";
import { formatAmount } from "@/lib/amount";
import { formatDate } from "@/lib/dates";
import { highlightTerms } from "@/lib/highlight";
import { searchResults } from "@/lib/queries";
import type { SearchHit, SearchMode } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";

const STEP = 20;
const MAX_RESULTS = 100;
const MODES: { value: SearchMode; label: string }[] = [
  { value: "hybrid", label: "Words and meaning" },
  { value: "keyword", label: "Exact words" },
  { value: "semantic", label: "Meaning" },
];

export function SearchView() {
  const { params, update } = useUrlState();
  const q = params.get("q") ?? "";
  const mode = MODES.find(({ value }) => value === params.get("mode"))?.value ?? "hybrid";
  const asked = Number(params.get("limit")) || STEP;
  const limit = Math.min(Math.max(asked, STEP), MAX_RESULTS);
  const filters = readFilters(params);
  const results = useQuery(searchResults({ ...filters, q, mode, limit }));

  return (
    <>
      <PageHeading title="Search" />
      <section aria-label="Search terms" className="mb-4 border border-line bg-surface p-3">
        <FilterForm
          key={`${q}|${mode}`}
          filters={filters}
          onApply={(values) => update({ ...values, mode, limit: null })}
          before={
            <div className="mb-3 flex flex-wrap items-end gap-3">
              <label className="min-w-0 flex-1 basis-60 sm:max-w-xl">
                <span className="mb-1 block text-muted">Search for</span>
                <input
                  className="control w-full"
                  type="search"
                  name="q"
                  defaultValue={q}
                  maxLength={500}
                  required
                />
              </label>
              <label>
                <span className="mb-1 block text-muted">Match</span>
                <select
                  className="control"
                  value={mode}
                  onChange={(event) => update({ mode: event.target.value, limit: null })}
                >
                  {MODES.map(({ value, label }) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <Button type="submit" kind="primary">
                Search
              </Button>
            </div>
          }
        />
        {Object.keys(filters).length > 0 && (
          <button
            type="button"
            className="link mt-3"
            onClick={() => update({ ...noFilters(), limit: null })}
          >
            Clear filters
          </button>
        )}
      </section>

      <section aria-label="Results" className="border border-line bg-surface">
        {q.trim() === "" ? (
          <Empty>Enter an invoice number, a name or a phrase from a document.</Empty>
        ) : results.isPending ? (
          <Loading what="results" />
        ) : results.isError && !results.data ? (
          <LoadError error={results.error} retry={() => void results.refetch()} />
        ) : results.data.length === 0 ? (
          <Empty>Nothing matches “{q}” with these filters.</Empty>
        ) : (
          <>
            {mode !== "keyword" && (
              <p className="border-b border-line px-3 py-2 text-muted">
                Best matches first. Later results may be only loosely related.
              </p>
            )}
            <ol className="divide-y divide-line">
              {results.data.map((hit, index) => (
                <Hit key={index} hit={hit} query={q} />
              ))}
            </ol>
            {results.data.length >= limit && limit < MAX_RESULTS && (
              <div className="border-t border-line p-3">
                <Button
                  disabled={results.isFetching}
                  onClick={() => update({ limit: Math.min(limit + STEP, MAX_RESULTS) })}
                >
                  Show more
                </Button>
              </div>
            )}
          </>
        )}
      </section>
    </>
  );
}

function Hit({ hit, query }: { hit: SearchHit; query: string }) {
  const { invoice, document_id, filename, page_number, snippet } = hit;
  const href = invoice
    ? `/invoices/${invoice.id}?page=${page_number}`
    : `/documents/${document_id}?page=${page_number}`;
  return (
    <li className="grid gap-x-6 gap-y-1 px-3 py-2.5 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <div className="min-w-0 wrap-anywhere">
        <div className="flex flex-wrap items-center gap-x-2">
          <Link className="link font-medium" href={href}>
            {invoice ? (invoice.invoice_number ?? "Invoice without a number") : filename}
          </Link>
          {invoice?.needs_review && <Tag tone="warn">Needs review</Tag>}
        </div>
        {invoice && (
          <>
            <div>{invoice.supplier_name}</div>
            <div className="tabular-nums">
              {invoice.total &&
                `${invoice.currency ?? ""} ${formatAmount(invoice.total, invoice.currency)}`.trim()}
              {invoice.invoice_date && (
                <span className="ml-3 text-muted">{formatDate(invoice.invoice_date)}</span>
              )}
            </div>
          </>
        )}
      </div>
      <div className="min-w-0 wrap-anywhere">
        <p className="line-clamp-4">
          <Highlighted segments={highlightTerms(snippet, query)} />
        </p>
        <p className="mt-0.5 text-muted">
          {invoice && `${filename}, `}page {page_number}
        </p>
      </div>
    </li>
  );
}
