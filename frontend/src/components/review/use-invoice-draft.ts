"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, sendJson } from "@/lib/api";
import {
  type Conflict,
  type Draft,
  type DraftLine,
  type EditableField,
  type InvoiceField,
  type InvoicePatch,
  type LineField,
  buildPatch,
  draftErrors,
  emptyLine,
  rebaseDraft,
  toDraft,
} from "@/lib/draft";
import { clearDraft, loadDraft, storeDraft } from "@/lib/draft-storage";
import { invoiceDetail } from "@/lib/queries";
import type { InvoiceDetail } from "@/lib/types";

/**
 * Holds the user's edits to one invoice. `server` is the newest copy known to the page and `base`
 * is the copy the edits were made on; the two differ once someone else has saved.
 */
export function useInvoiceDraft(server: InvoiceDetail) {
  const client = useQueryClient();
  const [stored] = useState(() => loadDraft(server.id));
  const [base, setBase] = useState(stored?.base ?? server);
  const [draft, setDraft] = useState<Draft>(() => stored?.draft ?? toDraft(server));
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [refused, setRefused] = useState(false);
  const [restored, setRestored] = useState(stored !== null);

  const patch = useMemo(() => buildPatch(base, draft), [base, draft]);
  const errors = useMemo(() => draftErrors(draft), [draft]);
  const outdated = server.version > base.version;

  if (outdated && !patch) {
    setBase(server);
    setDraft(toDraft(server));
  }

  useEffect(() => {
    if (patch) storeDraft({ base, draft });
    else clearDraft(base.id);
  }, [base, draft, patch]);

  const save = useMutation({
    mutationFn: (body: InvoicePatch) =>
      sendJson<InvoiceDetail>("PATCH", `/invoices/${base.id}`, body),
    onSuccess: (saved) => {
      client.setQueryData(invoiceDetail(saved.id).queryKey, saved);
      setBase(saved);
      setDraft(toDraft(saved));
      setConflicts([]);
      setRestored(false);
      void client.invalidateQueries({ queryKey: ["invoices", "list"] });
      void client.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) setRefused(true);
    },
  });

  const loadLatest = useMutation({
    mutationFn: () => client.fetchQuery({ ...invoiceDetail(base.id), staleTime: 0 }),
    onSuccess: (latest) => {
      const rebased = rebaseDraft(base, draft, latest);
      setBase(latest);
      setDraft(rebased.draft);
      setConflicts(rebased.conflicts);
      setRefused(false);
      save.reset();
    },
  });

  const setField = useCallback((field: InvoiceField, value: string) => {
    setDraft((now) => ({ ...now, fields: { ...now.fields, [field]: value } }));
  }, []);

  const setLine = useCallback((key: string, field: LineField, value: string) => {
    setDraft((now) => ({
      ...now,
      lines: now.lines.map((line) => (line.key === key ? { ...line, [field]: value } : line)),
    }));
  }, []);

  const addLine = useCallback((): DraftLine => {
    const line = emptyLine();
    setDraft((now) => ({ ...now, lines: [...now.lines, line] }));
    return line;
  }, []);

  const removeLine = useCallback((key: string) => {
    setDraft((now) => ({ ...now, lines: now.lines.filter((line) => line.key !== key) }));
  }, []);

  const toggleConfirmed = useCallback((field: EditableField) => {
    setDraft((now) => ({
      ...now,
      confirmed: now.confirmed.includes(field)
        ? now.confirmed.filter((name) => name !== field)
        : [...now.confirmed, field],
    }));
  }, []);

  const toggleAccepted = useCallback((key: string) => {
    setDraft((now) => ({
      ...now,
      accepted: now.accepted.includes(key)
        ? now.accepted.filter((accepted) => accepted !== key)
        : [...now.accepted, key],
    }));
  }, []);

  function takeLatest(field: EditableField) {
    const latest = toDraft(base);
    setDraft((now) =>
      field === "line_items"
        ? { ...now, lines: latest.lines }
        : { ...now, fields: { ...now.fields, [field]: latest.fields[field] } },
    );
    keepMine(field);
  }

  function keepMine(field: EditableField) {
    setConflicts((now) => now.filter((conflict) => conflict.field !== field));
  }

  function discard() {
    clearDraft(base.id);
    setBase(server);
    setDraft(toDraft(server));
    setConflicts([]);
    setRefused(false);
    setRestored(false);
    save.reset();
  }

  return {
    base,
    draft,
    patch,
    errors,
    conflicts,
    changedElsewhere: patch !== null && (refused || outdated),
    restored: restored && patch !== null,
    save,
    loadLatest,
    setField,
    setLine,
    addLine,
    removeLine,
    toggleConfirmed,
    toggleAccepted,
    takeLatest,
    keepMine,
    discard,
  };
}

export type InvoiceEditor = ReturnType<typeof useInvoiceDraft>;
