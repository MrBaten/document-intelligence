"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { isSpreadsheet, pageImageUrl } from "@/components/source-viewer";
import { documentDetail, documentPage, invoiceDetail } from "@/lib/queries";

function savesData(): boolean {
  // Not in every browser, and so not in the DOM types.
  const { connection } = navigator as Navigator & { connection?: { saveData?: boolean } };
  return connection?.saveData === true;
}

/**
 * Loads what the next invoice opens with, once the current page is shown: the server renders one
 * page at a time, so an earlier start would delay the page the user is waiting for. The copies
 * only fill the screen sooner. They count as stale, so opening the invoice asks for it again.
 */
export function usePrefetchNext(current: string, next: string | null, pageShown: boolean) {
  const client = useQueryClient();
  useEffect(() => {
    if (!pageShown || !next || next === current || savesData()) return;
    let left = false;
    async function load(id: string) {
      const invoice = await client.ensureQueryData(invoiceDetail(id));
      if (left) return;
      const document = await client.ensureQueryData(documentDetail(invoice.document_id));
      if (left) return;
      if (isSpreadsheet(document)) {
        await client.ensureQueryData(documentPage(document.id, invoice.page_start));
      } else {
        new Image().src = pageImageUrl(document.id, invoice.page_start);
      }
    }
    // Opening the invoice asks again and reports what went wrong.
    load(next).catch(() => undefined);
    return () => {
      left = true;
    };
  }, [client, current, next, pageShown]);
}
