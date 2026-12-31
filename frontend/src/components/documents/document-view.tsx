"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { InvoiceTable } from "@/components/invoices/invoice-table";
import { SourceViewer } from "@/components/source-viewer";
import {
  Button,
  ConfirmDialog,
  Empty,
  LoadError,
  Loading,
  Notice,
  PageHeading,
  Pagination,
  Panel,
  StatusTag,
  buttonClass,
} from "@/components/ui";
import { formatDuration, formatTimestamp } from "@/lib/dates";
import { formatBytes, sentenceCase, stageLabel } from "@/lib/format";
import { PAGE_SIZE, documentDetail, documentHistory, invoiceList, isActive } from "@/lib/queries";
import type { DocumentRecord } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";
import { DeleteDialog, useReprocess } from "./document-actions";
import { DocumentStage, PageProgress } from "./document-progress";

export function DocumentView({ id }: { id: string }) {
  const { data: document, error, refetch, isPending } = useQuery(documentDetail(id));
  if (isPending) return <Loading what="document" />;
  if (!document) return <LoadError error={error!} retry={() => void refetch()} />;
  return <DocumentPage document={document} />;
}

function DocumentPage({ document }: { document: DocumentRecord }) {
  const router = useRouter();
  const client = useQueryClient();
  const { params, update } = useUrlState();
  const [dialog, setDialog] = useState<"delete" | "reprocess" | null>(null);
  const active = isActive(document.status);
  const progress = `${document.status}/${document.stage}/${document.attempt}`;
  const seenProgress = useRef(progress);

  useEffect(() => {
    if (seenProgress.current === progress) return;
    seenProgress.current = progress;
    void client.invalidateQueries({ queryKey: ["documents", "history", document.id] });
    void client.invalidateQueries({ queryKey: ["invoices"] });
  }, [client, document.id, progress]);

  const page = Number(params.get("page"));
  const showPages = Number.isInteger(page) && page > 0;

  return (
    <>
      <PageHeading title={document.filename}>
        {!active && document.status !== "failed" && (
          <Link className={buttonClass()} href={`/compare?left=${document.id}`}>
            Compare
          </Link>
        )}
        <Button disabled={active} onClick={() => setDialog("reprocess")}>
          Reprocess
        </Button>
        <Button disabled={document.status === "processing"} onClick={() => setDialog("delete")}>
          Delete
        </Button>
      </PageHeading>

      <div className="space-y-4">
        <dl className="flex flex-wrap gap-x-8 gap-y-2 border border-line bg-surface px-3 py-2">
          <Fact label="Status">
            <StatusTag status={document.status} /> <DocumentStage document={document} />
          </Fact>
          <Fact label="Pages">
            <PageProgress document={document} />
          </Fact>
          <Fact label="Size">{formatBytes(document.size_bytes)}</Fact>
          <Fact label="Uploaded">{formatTimestamp(document.created_at)}</Fact>
          {document.finished_at && (
            <Fact label="Finished">{formatTimestamp(document.finished_at)}</Fact>
          )}
          {document.attempt > 1 && <Fact label="Attempt">{document.attempt}</Fact>}
        </dl>

        {document.status === "failed" && (
          <Notice tone="bad">{document.error_message ?? "Processing failed."}</Notice>
        )}

        {document.pages_total > 0 && (
          <Panel
            title="Pages"
            aside={
              <button
                type="button"
                className="link"
                aria-expanded={showPages}
                onClick={() => update({ page: showPages ? null : 1 })}
              >
                {showPages ? "Hide" : "Show"}
              </button>
            }
          >
            {showPages && (
              <SourceViewer
                document={document}
                page={Math.min(page, document.pages_total)}
                onPageChange={(next) => update({ page: next })}
                className="h-[80vh] border-0"
              />
            )}
          </Panel>
        )}

        <DocumentInvoices document={document} />

        <History document={document} />
      </div>

      {dialog === "delete" && (
        <DeleteDialog
          document={document}
          onDeleted={() => router.replace("/documents")}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === "reprocess" && (
        <ReprocessDialog document={document} onClose={() => setDialog(null)} />
      )}
    </>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="tabular-nums">{children}</dd>
    </div>
  );
}

function ReprocessDialog({ document, onClose }: { document: DocumentRecord; onClose: () => void }) {
  const [fromStart, setFromStart] = useState(false);
  // Only a failed document has finished steps to continue from.
  const resumable = document.status === "failed";
  const reprocess = useReprocess();
  return (
    <ConfirmDialog
      title="Reprocess document"
      confirmLabel="Reprocess"
      pending={reprocess.isPending}
      error={reprocess.error}
      onConfirm={() =>
        reprocess.mutate({ id: document.id, fromStart }, { onSuccess: () => onClose() })
      }
      onClose={onClose}
    >
      {resumable && (
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            className="size-4 accent-ink"
            checked={fromStart}
            onChange={(event) => setFromStart(event.target.checked)}
          />
          Start again from the first page
        </label>
      )}
      <p>
        {resumable && !fromStart
          ? "Processing continues from the step that failed."
          : "The invoices of this document and their corrections are deleted, then extracted again."}
      </p>
    </ConfirmDialog>
  );
}

function DocumentInvoices({ document }: { document: DocumentRecord }) {
  const { params, update, offset } = useUrlState();
  const needsReview = params.get("needs_review") === "true";
  const invoices = useQuery(
    invoiceList({
      document_id: document.id,
      needs_review: needsReview ? "true" : undefined,
      offset,
    }),
  );

  return (
    <Panel
      title={invoices.data && !needsReview ? `Invoices (${invoices.data.total})` : "Invoices"}
      aside={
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
      }
    >
      {invoices.isPending ? (
        <Loading what="invoices" />
      ) : invoices.isError && !invoices.data ? (
        <LoadError error={invoices.error} retry={() => void invoices.refetch()} />
      ) : invoices.data.items.length === 0 ? (
        <Empty>
          {needsReview
            ? "No invoices in this document need review."
            : isActive(document.status)
              ? "Invoices appear here once they are extracted."
              : "No invoices were found in this document."}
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
    </Panel>
  );
}

function History({ document }: { document: DocumentRecord }) {
  const history = useQuery(documentHistory(document.id));
  return (
    <Panel title="Processing history">
      {history.isPending ? (
        <Loading what="history" />
      ) : history.isError && !history.data ? (
        <LoadError error={history.error} retry={() => void history.refetch()} />
      ) : history.data.length === 0 ? (
        <Empty>Processing has not started.</Empty>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Time</th>
              <th scope="col">Step</th>
              <th scope="col">Result</th>
              <th scope="col" className="max-sm:hidden">
                Message
              </th>
              <th scope="col" className="number">
                Duration
              </th>
            </tr>
          </thead>
          <tbody>
            {history.data.map((event, index) => (
              <tr key={index}>
                <td className="tabular-nums sm:whitespace-nowrap">
                  {formatTimestamp(event.created_at)}
                  {document.attempt > 1 && (
                    <div className="text-muted">Attempt {event.attempt}</div>
                  )}
                </td>
                <td className="sm:whitespace-nowrap">{stageLabel(event.stage)}</td>
                <td className={event.status === "failed" ? "text-bad" : ""}>
                  {sentenceCase(event.status)}
                  {event.message && (
                    <div className="wrap-anywhere text-muted sm:hidden">{event.message}</div>
                  )}
                </td>
                <td className="w-full wrap-anywhere max-sm:hidden">{event.message}</td>
                <td className="number">
                  {event.duration_ms === null ? "" : formatDuration(event.duration_ms)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
