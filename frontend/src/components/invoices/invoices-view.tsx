"use client";

import { useQuery } from "@tanstack/react-query";
import { Empty, LoadError, Loading, PageHeading, Pagination, buttonClass } from "@/components/ui";
import { API_BASE, queryString } from "@/lib/api";
import { PAGE_SIZE, invoiceList } from "@/lib/queries";
import { useUrlState } from "@/lib/use-url-state";
import { FilterForm, noFilters, readFilters } from "./filter-form";
import { InvoiceTable } from "./invoice-table";

export function InvoicesView() {
  const { params, update, offset } = useUrlState();
  const filters = readFilters(params);
  const needsReview = params.get("needs_review") === "true";
  const applied = { ...filters, needs_review: needsReview ? "true" : undefined };
  const invoices = useQuery(invoiceList({ ...applied, offset }));
  const filtered = needsReview || Object.keys(filters).length > 0;

  return (
    <>
      <PageHeading title="Invoices">
        {(["xlsx", "csv"] as const).map((format) => (
          <a
            key={format}
            className={buttonClass()}
            href={`${API_BASE}/invoices/export${queryString({ ...applied, format })}`}
            download
          >
            {format === "xlsx" ? "Export Excel" : "Export CSV"}
          </a>
        ))}
      </PageHeading>
      <section aria-label="Invoice list" className="border border-line bg-surface">
        <div className="border-b border-line p-3">
          <FilterForm
            filters={filters}
            onApply={(values) => update({ ...values, offset: null })}
          />
          <div className="mt-3 flex items-center gap-5">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                className="size-4 accent-ink"
                checked={needsReview}
                onChange={(event) =>
                  update({ needs_review: event.target.checked ? "true" : null, offset: null })
                }
              />
              Needs review only
            </label>
            {filtered && (
              <button
                type="button"
                className="link"
                onClick={() => update({ ...noFilters(), needs_review: null, offset: null })}
              >
                Clear filters
              </button>
            )}
          </div>
        </div>
        {invoices.isPending ? (
          <Loading what="invoices" />
        ) : invoices.isError && !invoices.data ? (
          <LoadError error={invoices.error} retry={() => void invoices.refetch()} />
        ) : invoices.data.items.length === 0 ? (
          <Empty>
            {filtered
              ? "No invoices match these filters."
              : "No invoices yet. They appear here after a document is processed."}
          </Empty>
        ) : (
          <InvoiceTable invoices={invoices.data.items} />
        )}
        {invoices.data && (
          <Pagination
            offset={offset}
            limit={PAGE_SIZE}
            total={invoices.data.total}
            onChange={(next) => update({ offset: next || null })}
          />
        )}
      </section>
    </>
  );
}
