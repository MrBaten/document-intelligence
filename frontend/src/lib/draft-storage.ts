import { type Draft, emptyLine } from "./draft";
import type { InvoiceDetail } from "./types";

export interface StoredDraft {
  base: InvoiceDetail;
  draft: Draft;
}

const storageKey = (invoiceId: string) => `invoice-draft:${invoiceId}`;

/** Unsaved edits are kept for this browser tab, so signing in again does not lose them. */
export function storeDraft(stored: StoredDraft): void {
  try {
    sessionStorage.setItem(storageKey(stored.base.id), JSON.stringify(stored));
  } catch {
    // Storage is full or blocked. The edits are still on screen.
  }
}

export function clearDraft(invoiceId: string): void {
  try {
    sessionStorage.removeItem(storageKey(invoiceId));
  } catch {
    // Storage is blocked, so nothing was stored.
  }
}

export function loadDraft(invoiceId: string): StoredDraft | null {
  try {
    const text = sessionStorage.getItem(storageKey(invoiceId));
    if (!text) return null;
    const { base, draft } = JSON.parse(text) as StoredDraft;
    const lines = draft.lines.map((line) => ({ ...line, key: emptyLine().key }));
    return { base, draft: { ...draft, lines } };
  } catch {
    return null;
  }
}
