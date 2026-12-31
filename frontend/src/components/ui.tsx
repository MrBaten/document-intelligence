"use client";

import { type ComponentProps, type ReactNode, useEffect, useId, useRef } from "react";
import { STATUS_LABELS } from "@/lib/format";
import type { DocumentStatus } from "@/lib/types";

type Tone = "neutral" | "ok" | "warn" | "bad" | "busy";

const TONES: Record<Tone, string> = {
  neutral: "bg-page text-muted",
  ok: "bg-ok-tint text-ok",
  warn: "bg-warn-tint text-warn",
  bad: "bg-bad-tint text-bad",
  busy: "bg-busy-tint text-busy",
};

const BUTTONS = {
  primary: "border-ink bg-ink text-white hover:bg-[#33413d]",
  secondary: "border-edge bg-surface hover:bg-page",
  danger: "border-bad bg-bad text-white hover:bg-[#8a1712]",
};

export function buttonClass(kind: keyof typeof BUTTONS = "secondary"): string {
  return `inline-flex h-8 items-center justify-center rounded-[3px] border px-3 font-medium whitespace-nowrap disabled:cursor-not-allowed disabled:border-line disabled:bg-page disabled:text-muted ${BUTTONS[kind]}`;
}

export function Button({
  kind = "secondary",
  className = "",
  ...props
}: ComponentProps<"button"> & { kind?: keyof typeof BUTTONS }) {
  return <button type="button" {...props} className={`${buttonClass(kind)} ${className}`} />;
}

export function Tag({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-block rounded-[2px] px-1.5 text-xs/5 font-medium whitespace-nowrap ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}

const STATUS_TONES: Record<DocumentStatus, Tone> = {
  queued: "neutral",
  processing: "busy",
  completed: "ok",
  needs_review: "warn",
  failed: "bad",
};

export function StatusTag({ status }: { status: DocumentStatus }) {
  return <Tag tone={STATUS_TONES[status]}>{STATUS_LABELS[status]}</Tag>;
}

export function Notice({
  tone,
  children,
  action,
}: {
  tone: Exclude<Tone, "neutral">;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div
      role={tone === "bad" ? "alert" : "status"}
      className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-[3px] px-3 py-2 ${TONES[tone]}`}
    >
      <div className="min-w-0">{children}</div>
      {action}
    </div>
  );
}

export function LoadError({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div className="p-3">
      <Notice tone="bad" action={<Button onClick={retry}>Try again</Button>}>
        {error.message}
      </Notice>
    </div>
  );
}

export function Loading({ what }: { what: string }) {
  return (
    <p role="status" className="px-3 py-6 text-muted">
      Loading {what}
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-3 py-6 text-muted">{children}</div>;
}

export function PageHeading({ title, children }: { title: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
      <h1 className="min-w-0 text-lg font-semibold wrap-anywhere">{title}</h1>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Panel({
  title,
  aside,
  children,
}: {
  title?: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section
      aria-labelledby={title ? heading : undefined}
      className="min-w-0 border border-line bg-surface"
    >
      {title && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
          <h2 id={heading} className="font-semibold">
            {title}
          </h2>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function Pagination({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  if (total === 0) return null;
  return (
    <nav
      aria-label="Pages of results"
      className="flex items-center justify-between gap-3 border-t border-line px-3 py-2"
    >
      <span className="text-muted tabular-nums">
        {Math.min(offset + 1, total)}–{Math.min(offset + limit, total)} of {total}
      </span>
      <span className="flex gap-2">
        <Button disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
          Previous
        </Button>
        <Button disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
          Next
        </Button>
      </span>
    </nav>
  );
}

export function ConfirmDialog({
  title,
  confirmLabel,
  danger = false,
  pending,
  error,
  onConfirm,
  onClose,
  children,
}: {
  title: string;
  confirmLabel: string;
  danger?: boolean;
  pending: boolean;
  error: Error | null;
  onConfirm: () => void;
  onClose: () => void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby={heading}
      onClose={onClose}
      className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-[4px] border border-edge bg-surface p-4 text-ink backdrop:bg-ink/40"
    >
      <h2 id={heading} className="text-base font-semibold">
        {title}
      </h2>
      <div className="mt-2 mb-4 space-y-3 wrap-anywhere">
        {children}
        {error && <Notice tone="bad">{error.message}</Notice>}
      </div>
      <div className="flex justify-end gap-2">
        <Button onClick={() => dialog.current?.close()}>Cancel</Button>
        <Button kind={danger ? "danger" : "primary"} disabled={pending} onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  );
}
