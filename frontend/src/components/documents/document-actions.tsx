"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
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
