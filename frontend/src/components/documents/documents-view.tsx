"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { Button, Empty, LoadError, Loading, Notice, PageHeading, Pagination, StatusTag } from "@/components/ui";
import { formatTimestamp } from "@/lib/dates";
import { STATUS_LABELS, formatBytes } from "@/lib/format";
import { PAGE_SIZE, documentList, isActive } from "@/lib/queries";
import type { DocumentRecord } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";
import { DeleteDialog, ReprocessDialog, useReprocess } from "./document-actions";
import { DocumentStage, PageProgress } from "./document-progress";
import { UploadPanel } from "./upload-panel";

export function DocumentsView() {
  const { params, update, offset } = useUrlState();
  const status = params.get("status") ?? "";
  const q = params.get("q") ?? "";
  const documents = useQuery(documentList({ status, q, offset }));
  const filtered = status !== "" || q !== "";

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = String(new FormData(event.currentTarget).get("q")).trim();
    update({ q: text, offset: null });
  }

  return (
    <>
      <PageHeading title="Documents" />
      <UploadPanel>
        <section aria-label="Uploaded documents" className="border border-line bg-surface">
          <form
            key={q}
            onSubmit={search}
            className="flex flex-wrap items-end gap-3 border-b border-line p-3"
          >
            <label>
              <span className="mb-1 block text-muted">Status</span>
              <select
                className="control"
                value={status}
                onChange={(event) => update({ status: event.target.value, offset: null })}
              >
                <option value="">All</option>
                {Object.entries(STATUS_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="min-w-0 flex-1 sm:max-w-72">
              <span className="mb-1 block text-muted">File name</span>
              <input
                className="control w-full"
                type="search"
                name="q"
                defaultValue={q}
                maxLength={200}
              />
            </label>
            <Button type="submit">Filter</Button>
            {filtered && (
              <button
                type="button"
                className="link h-8"
                onClick={() => update({ q: null, status: null, offset: null })}
              >
                Clear
              </button>
            )}
          </form>

          {documents.isPending ? (
            <Loading what="documents" />
          ) : documents.isError && !documents.data ? (
            <LoadError error={documents.error} retry={() => void documents.refetch()} />
          ) : documents.data.items.length === 0 ? (
            <Empty>
              {filtered
                ? "No documents match these filters."
                : offset > 0
                  ? "No documents on this page."
                  : "No documents yet. Choose files above to start."}
            </Empty>
          ) : (
            <DocumentTable documents={documents.data.items} />
          )}
          {documents.data && (
            <Pagination
              offset={offset}
              limit={PAGE_SIZE}
              total={documents.data.total}
              onChange={(next) => update({ offset: next || null })}
            />
          )}
        </section>
      </UploadPanel>
    </>
  );
}

function DocumentTable({ documents }: { documents: DocumentRecord[] }) {
  const [deleting, setDeleting] = useState<DocumentRecord | null>(null);
  const [choosing, setChoosing] = useState<DocumentRecord | null>(null);
  const retry = useReprocess();

  function retryDocument(document: DocumentRecord) {
    // Retrying failed invoices deletes values entered in them, so that needs a choice first.
    if (document.failed_invoices > 0) setChoosing(document);
    else retry.mutate({ id: document.id, fromStart: false });
  }

  return (
    <>
      {retry.isError && (
        <div className="p-3">
          <Notice tone="bad">{retry.error.message}</Notice>
        </div>
      )}
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">File</th>
            <th scope="col">Status</th>
            <th scope="col" className="max-lg:hidden">
              Stage
            </th>
            <th scope="col" className="number max-sm:hidden">
              Pages
            </th>
            <th scope="col" className="number max-md:hidden">
              Size
            </th>
            <th scope="col" className="number max-md:hidden">
              Uploaded
            </th>
            <th scope="col">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {documents.map((document) => {
            const { id, filename, status, error_message, failed_invoices } = document;
            const retryable = status === "failed" || (failed_invoices > 0 && !isActive(status));
            const retrying = retry.isPending && retry.variables.id === id;
            return (
              <tr key={id}>
                <td className="w-full wrap-anywhere">
                  <Link className="link font-medium" href={`/documents/${id}`}>
                    {filename}
                  </Link>
                  <div className="text-muted tabular-nums md:hidden">
                    {formatBytes(document.size_bytes)}, {formatTimestamp(document.created_at)}
                  </div>
                  {status === "failed" && error_message && (
                    <div className="text-bad">{error_message}</div>
                  )}
                  {failed_invoices > 0 && !isActive(status) && status !== "failed" && (
                    <div className="text-bad">
                      {failed_invoices} {failed_invoices === 1 ? "invoice" : "invoices"} could not be
                      extracted
                    </div>
                  )}
                </td>
                <td>
                  <StatusTag status={status} />
                  <div className="mt-0.5 text-muted tabular-nums sm:hidden">
                    <PageProgress document={document} />{" "}
                    {document.pages_total > 0 && "pages"}
                  </div>
                </td>
                <td className="whitespace-nowrap max-lg:hidden">
                  <DocumentStage document={document} />
                </td>
                <td className="number max-sm:hidden">
                  <PageProgress document={document} />
                </td>
                <td className="number max-md:hidden">{formatBytes(document.size_bytes)}</td>
                <td className="number max-md:hidden">{formatTimestamp(document.created_at)}</td>
                <td>
                  <div className="flex justify-end gap-x-3 max-sm:flex-col max-sm:items-end max-sm:gap-y-1">
                    {retryable && (
                      <button
                        type="button"
                        className="link"
                        aria-label={`Retry ${filename}`}
                        disabled={retrying}
                        onClick={() => retryDocument(document)}
                      >
                        Retry
                      </button>
                    )}
                    <button
                      type="button"
                      className="link disabled:text-muted disabled:no-underline"
                      aria-label={`Delete ${filename}`}
                      disabled={status === "processing"}
                      title={status === "processing" ? "Wait until processing ends" : undefined}
                      onClick={() => setDeleting(document)}
                    >
                      Delete
                    </button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {choosing && <ReprocessDialog document={choosing} onClose={() => setChoosing(null)} />}
      {deleting && <DeleteDialog document={deleting} onClose={() => setDeleting(null)} />}
    </>
  );
}
