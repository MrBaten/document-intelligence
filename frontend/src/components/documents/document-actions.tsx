"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ConfirmDialog } from "@/components/ui";
import { api } from "@/lib/api";
import type { DocumentRecord } from "@/lib/types";

export function useReprocess() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, fromStart }: { id: string; fromStart: boolean }) =>
      api<DocumentRecord>(`/documents/${id}/reprocess?from_start=${fromStart}`, { method: "POST" }),
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ["documents"] }),
        client.invalidateQueries({ queryKey: ["invoices"] }),
      ]),
  });
}

const invoices = (count: number) => (count === 1 ? "1 invoice" : `${count} invoices`);

function partialRetry({ status, failed_invoices: failed }: DocumentRecord) {
  const failedOnes = `The ${invoices(failed)} that failed ${failed === 1 ? "is" : "are"} extracted again.`;
  if (status === "failed") {
    return {
      label: "Continue from where it stopped",
      effect: `Pages and invoices that were already read are kept.${failed > 0 ? ` ${failedOnes}` : ""}`,
    };
  }
  if (failed > 0) {
    return {
      label: "Extract only the failed invoices again",
      effect: `${failedOnes} All other invoices and their corrections are kept.`,
    };
  }
  return null;
}

export function ReprocessDialog({
  document,
  onClose,
}: {
  document: DocumentRecord;
  onClose: () => void;
}) {
  const partial = partialRetry(document);
  const [startOver, setStartOver] = useState(partial === null);
  const reprocess = useReprocess();
  const startOverEffect =
    "All invoices of this document and their corrections are deleted. Every page is read and extracted again. This cannot be undone.";
  const choices = partial && [
    { ...partial, value: false },
    { label: "Start over", effect: startOverEffect, value: true },
  ];

  return (
    <ConfirmDialog
      title="Reprocess document"
      confirmLabel={reprocess.isPending ? "Starting" : "Reprocess"}
      danger={startOver}
      pending={reprocess.isPending}
      error={reprocess.error}
      onConfirm={() =>
        reprocess.mutate({ id: document.id, fromStart: startOver }, { onSuccess: () => onClose() })
      }
      onClose={onClose}
    >
      <p className="font-medium">{document.filename}</p>
      {choices ? (
        <fieldset className="space-y-3">
          <legend className="sr-only">What to process again</legend>
          {choices.map(({ label, effect, value }) => (
            <label key={label} className="flex items-start gap-2">
              <input
                type="radio"
                name="start-over"
                className="mt-0.5 size-4 shrink-0 accent-ink"
                checked={startOver === value}
                disabled={reprocess.isPending}
                onChange={() => setStartOver(value)}
              />
              <span>
                {label}
                <span className="block text-muted">{effect}</span>
              </span>
            </label>
          ))}
        </fieldset>
      ) : (
        <p>{startOverEffect}</p>
      )}
    </ConfirmDialog>
  );
}

export function DeleteDialog({
  document,
  onDeleted,
  onClose,
}: {
  document: DocumentRecord;
  onDeleted?: () => void;
  onClose: () => void;
}) {
  const client = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api<void>(`/documents/${document.id}`, { method: "DELETE" }),
    onSuccess: () => {
      onDeleted?.();
      onClose();
      void client.invalidateQueries({ queryKey: ["documents", "list"] });
      void client.invalidateQueries({ queryKey: ["documents", "finished"] });
      void client.invalidateQueries({ queryKey: ["invoices", "list"] });
    },
  });
  return (
    <ConfirmDialog
      title="Delete document"
      confirmLabel={remove.isPending ? "Deleting" : "Delete"}
      danger
      pending={remove.isPending}
      error={remove.error}
      onConfirm={() => remove.mutate()}
      onClose={onClose}
    >
      <p>
        Delete <strong>{document.filename}</strong>, its invoices and their corrections? This cannot
        be undone.
      </p>
    </ConfirmDialog>
  );
}
