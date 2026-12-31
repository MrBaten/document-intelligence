"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { API_BASE } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { type Segment, highlightPhrase } from "@/lib/highlight";
import { documentPage } from "@/lib/queries";
import type { DocumentRecord } from "@/lib/types";
import { Button, Empty, LoadError, Loading, Notice } from "./ui";

const SPREADSHEETS = new Set(["xlsx", "xls", "csv"]);
const ZOOM_STEPS = [50, 75, 100, 125, 150, 200, 300, 400];

/** Spreadsheets have no page images; their text is shown instead. */
export function isSpreadsheet(document: DocumentRecord): boolean {
  return SPREADSHEETS.has(document.file_type);
}

export function pageImageUrl(documentId: string, page: number): string {
  return `${API_BASE}/documents/${documentId}/pages/${page}/image`;
}

export function Highlighted({ segments }: { segments: Segment[] }) {
  return segments.map((segment, index) =>
    segment.match ? <mark key={index}>{segment.text}</mark> : segment.text,
  );
}

export function SourceViewer({
  document,
  page,
  onPageChange,
  onPageShown,
  evidence = null,
  evidenceLabel,
  className = "",
}: {
  document: DocumentRecord;
  page: number;
  onPageChange: (page: number) => void;
  /** Called when a page has loaded or failed to load. */
  onPageShown?: () => void;
  evidence?: string | null;
  evidenceLabel?: string;
  className?: string;
}) {
  const spreadsheet = isSpreadsheet(document);
  const [wantsText, setWantsText] = useState(false);
  const [zoom, setZoom] = useState(100);
  const showText = spreadsheet || wantsText;
  const last = Math.max(document.pages_total, 1);
  const unit = spreadsheet ? "Sheet" : "Page";

  function goTo(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = event.currentTarget.elements.namedItem("page") as HTMLInputElement;
    const wanted = Number.parseInt(input.value, 10);
    if (Number.isNaN(wanted)) input.value = String(page);
    else onPageChange(Math.min(Math.max(wanted, 1), last));
  }

  return (
    <section
      aria-label="Source document"
      className={`flex min-w-0 flex-col border border-line bg-surface ${className}`}
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2 border-b border-line px-2 py-1.5 sm:gap-x-4">
        <form key={page} onSubmit={goTo} className="flex items-center gap-1.5">
          <Button
            aria-label={`Previous ${unit.toLowerCase()}`}
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            ‹
          </Button>
          <label className="relative flex items-center gap-1.5">
            <span className="max-sm:sr-only">{unit}</span>
            <input
              name="page"
              className="control control-number w-12"
              inputMode="numeric"
              defaultValue={page}
            />
          </label>
          <span className="text-muted tabular-nums">of {last}</span>
          <Button
            aria-label={`Next ${unit.toLowerCase()}`}
            disabled={page >= last}
            onClick={() => onPageChange(page + 1)}
          >
            ›
          </Button>
        </form>
        {!showText && (
          <div role="group" aria-label="Zoom" className="flex items-center gap-1.5">
            <Button
              aria-label="Zoom out"
              disabled={zoom === ZOOM_STEPS[0]}
              onClick={() => setZoom((now) => ZOOM_STEPS.findLast((step) => step < now) ?? now)}
            >
              −
            </Button>
            <button
              type="button"
              className="w-11 text-center tabular-nums max-sm:hidden"
              aria-label={`Zoom ${zoom}%. Fit to width`}
              title="Fit to width"
              onClick={() => setZoom(100)}
            >
              {zoom}%
            </button>
            <Button
              aria-label="Zoom in"
              disabled={zoom === ZOOM_STEPS.at(-1)}
              onClick={() => setZoom((now) => ZOOM_STEPS.find((step) => step > now) ?? now)}
            >
              +
            </Button>
          </div>
        )}
        {!spreadsheet && (
          <Button
            className="ml-auto"
            aria-pressed={wantsText}
            onClick={() => setWantsText((shown) => !shown)}
          >
            {wantsText ? "Show image" : "Show text"}
          </Button>
        )}
      </div>
      {evidence && (
        <p className="max-h-15 overflow-y-auto border-b border-line px-3 py-1 wrap-anywhere">
          <span className="text-muted">{evidenceLabel}</span> <mark>{evidence}</mark>
        </p>
      )}
      {showText ? (
        <PageText
          documentId={document.id}
          page={page}
          evidence={evidence}
          onShown={onPageShown}
        />
      ) : (
        <PageImage
          key={page}
          documentId={document.id}
          page={page}
          zoom={zoom}
          onShown={onPageShown}
        />
      )}
    </section>
  );
}

function PageImage({
  documentId,
  page,
  zoom,
  onShown,
}: {
  documentId: string;
  page: number;
  zoom: number;
  onShown?: () => void;
}) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [attempt, setAttempt] = useState(0);
  const retry = attempt > 0 ? `?retry=${attempt}` : "";

  function settle(result: "ready" | "failed") {
    setState(result);
    onShown?.();
  }

  return (
    <div
      tabIndex={0}
      role="region"
      aria-label={`Page ${page} image`}
      className="min-h-0 flex-1 overflow-auto bg-page"
    >
      {state === "loading" && <Loading what={`page ${page}`} />}
      {state === "failed" && (
        <LoadError
          error={new Error(`The image of page ${page} could not be loaded.`)}
          retry={() => {
            setState("loading");
            setAttempt((count) => count + 1);
          }}
        />
      )}
      {state !== "failed" && (
        // The image needs the session cookie, so the image optimizer cannot fetch it.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          key={attempt}
          src={pageImageUrl(documentId, page) + retry}
          alt={`Page ${page} of the document`}
          className={`h-auto max-w-none ${state === "loading" ? "invisible" : ""}`}
          style={{ width: `${zoom}%` }}
          onLoad={() => settle("ready")}
          onError={() => settle("failed")}
        />
      )}
    </div>
  );
}

function PageText({
  documentId,
  page,
  evidence,
  onShown,
}: {
  documentId: string;
  page: number;
  evidence: string | null;
  onShown?: () => void;
}) {
  const content = useQuery(documentPage(documentId, page));
  const settled = !content.isPending;
  useEffect(() => {
    if (settled) onShown?.();
  }, [settled, onShown]);
  if (content.isPending) return <Loading what={`page ${page}`} />;
  if (content.isError) {
    return <LoadError error={content.error} retry={() => void content.refetch()} />;
  }
  const { text, error, sheet_name, method, confidence } = content.data;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {(sheet_name || method === "ocr") && (
        <p className="border-b border-line px-3 py-1.5 text-muted">
          {sheet_name ??
            `Read by OCR${confidence === null ? "" : `, ${formatPercent(confidence)} confidence`}`}
        </p>
      )}
      {error && (
        <div className="p-3">
          <Notice tone="bad">{error}</Notice>
        </div>
      )}
      {text ? (
        <pre
          tabIndex={0}
          aria-label={`Page ${page} text`}
          className="min-h-0 flex-1 overflow-auto p-3 font-mono text-xs/5 whitespace-pre"
        >
          <Highlighted segments={highlightPhrase(text, evidence)} />
        </pre>
      ) : (
        !error && <Empty>No text on this page.</Empty>
      )}
    </div>
  );
}
