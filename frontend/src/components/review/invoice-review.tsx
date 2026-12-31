"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, type KeyboardEvent, useCallback, useRef, useState } from "react";
import { SourceViewer } from "@/components/source-viewer";
import { Button, LoadError, Loading, Notice, Panel, Tag, buttonClass } from "@/components/ui";
import { countChanges } from "@/lib/draft";
import { fieldLabel, pageRange } from "@/lib/format";
import { documentDetail, invoiceDetail, reviewNeighbours } from "@/lib/queries";
import type { DocumentRecord, InvoiceDetail, ReviewNeighbours } from "@/lib/types";
import { ConflictNotice } from "./conflict-notice";
import { CorrectionHistory } from "./correction-history";
import { FieldList } from "./field-list";
import { IssueList } from "./issue-list";
import { LineItems } from "./line-items";
import { useInvoiceDraft } from "./use-invoice-draft";
import { useLeaveGuard } from "./use-leave-guard";
import { usePrefetchNext } from "./use-prefetch-next";

export function InvoiceReview({ id }: { id: string }) {
  const invoice = useQuery(invoiceDetail(id));
  const documentId = invoice.data?.document_id;
  const document = useQuery({
    ...documentDetail(documentId ?? ""),
    enabled: documentId !== undefined,
  });
  if (invoice.data && document.data) {
    return <ReviewScreen invoice={invoice.data} document={document.data} />;
  }
  if (invoice.isError) {
    return <LoadError error={invoice.error} retry={() => void invoice.refetch()} />;
  }
  if (document.isError) {
    return <LoadError error={document.error} retry={() => void document.refetch()} />;
  }
  return <Loading what="invoice" />;
}

function ReviewScreen({
  invoice,
  document,
}: {
  invoice: InvoiceDetail;
  document: DocumentRecord;
}) {
  const router = useRouter();
  const requestedPage = Number(useSearchParams().get("page"));
  const editor = useInvoiceDraft(invoice);
  const { base, patch, errors, save } = editor;
  const [page, setPage] = useState(requestedPage > 0 ? requestedPage : base.page_start);
  const [selected, setSelected] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const neighbours = useQuery(reviewNeighbours(invoice.id));
  const next = neighbours.data?.next ?? null;
  const [pageShown, setPageShown] = useState(false);
  const onPageShown = useCallback(() => setPageShown(true), []);

  useLeaveGuard(patch !== null, editor.discard);
  usePrefetchNext(invoice.id, next, pageShown);

  const source = selected ? base.sources[selected] : undefined;
  const evidence = source?.page === page ? source.evidence : null;
  const invalid = Object.keys(errors).length > 0;
  const blocked = !patch || invalid || editor.changedElsewhere || save.isPending;
  const changes = patch ? countChanges(base, editor.draft, patch) : 0;

  function select(field: string) {
    setSelected(field);
    const sourcePage = base.sources[field]?.page;
    if (sourcePage) setPage(sourcePage);
  }

  function submit(thenOpen: string | null) {
    if (blocked || !patch) return;
    save.mutate(patch, {
      onSuccess: (saved) => {
        if (thenOpen && !saved.needs_review) router.push(`/invoices/${thenOpen}`);
      },
    });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    submit(null);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key.toLowerCase() === "s" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      form.current?.requestSubmit();
    }
  }

  return (
    <div onKeyDown={onKeyDown}>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div className="min-w-0">
          <h1 className="flex flex-wrap items-center gap-x-3 text-lg font-semibold wrap-anywhere">
            {base.invoice_number ?? "Invoice without a number"}
            <Tag tone={base.needs_review ? "warn" : "ok"}>
              {base.needs_review ? "Needs review" : "No review needed"}
            </Tag>
          </h1>
          <p className="text-muted">
            <Link className="link wrap-anywhere" href={`/documents/${document.id}`}>
              {document.filename}
            </Link>
            , {base.page_start === base.page_end ? "page" : "pages"}{" "}
            {pageRange(base.page_start, base.page_end)}
          </p>
        </div>
        <ReviewNavigation neighbours={neighbours.data} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <SourceViewer
          document={document}
          page={page}
          onPageChange={setPage}
          onPageShown={onPageShown}
          evidence={evidence}
          evidenceLabel={selected ? fieldLabel(selected) : undefined}
          className="sticky top-0 z-10 h-[42vh] max-lg:-mx-3 max-lg:border-b-edge lg:top-3 lg:h-[calc(100vh-1.5rem)]"
        />

        <form ref={form} onSubmit={onSubmit} className="min-w-0 space-y-4">
          {editor.restored && (
            <Notice tone="busy">Your unsaved changes were restored.</Notice>
          )}
          <IssueList issues={base.issues} editor={editor} onSelect={select} />
          <Panel title="Fields">
            <FieldList editor={editor} selected={selected} onSelect={select} />
          </Panel>
          <LineItems editor={editor} />

          <div className="sticky bottom-0 z-10 border border-edge bg-surface px-3 py-2">
            <ConflictNotice editor={editor} />
            {save.isError && !editor.changedElsewhere && (
              <div className="mb-2">
                <Notice tone="bad">{save.error.message}</Notice>
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p role="status" className={invalid ? "text-bad" : "text-muted"}>
                {save.isPending
                  ? "Saving"
                  : invalid
                    ? "Correct the marked values to save"
                    : patch
                      ? `${changes} unsaved ${changes === 1 ? "change" : "changes"}`
                      : save.isSuccess
                        ? base.needs_review
                          ? "Saved. This invoice still needs review."
                          : "Saved"
                        : "No changes"}
              </p>
              <div className="flex gap-2">
                <Button disabled={!patch || save.isPending} onClick={editor.discard}>
                  Discard
                </Button>
                {next && (
                  <Button disabled={blocked} onClick={() => submit(next)}>
                    Save and next
                  </Button>
                )}
                <Button type="submit" kind="primary" disabled={blocked}>
                  Save
                </Button>
              </div>
            </div>
          </div>

          <CorrectionHistory corrections={base.corrections} currency={base.currency} />
        </form>
      </div>
    </div>
  );
}

function ReviewNavigation({ neighbours }: { neighbours: ReviewNeighbours | undefined }) {
  if (!neighbours || neighbours.total === 0) return null;
  const { previous, next, position, total } = neighbours;
  return (
    <nav aria-label="Invoices needing review" className="flex items-center gap-2">
      <span className="mr-1 text-muted tabular-nums">
        {position ? `${position} of ${total} to review` : `${total} to review`}
      </span>
      <Step href={previous}>Previous</Step>
      <Step href={next}>Next</Step>
    </nav>
  );
}

function Step({ href, children }: { href: string | null; children: string }) {
  if (!href) return <Button disabled>{children}</Button>;
  return (
    <Link className={buttonClass()} href={`/invoices/${href}`}>
      {children}
    </Link>
  );
}
