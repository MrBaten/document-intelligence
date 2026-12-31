"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { redirectIfSignedOut } from "@/lib/session";
import type { RejectedFile } from "@/lib/types";
import { batchFiles, splitOversized, uploadBatch } from "@/lib/upload";

export interface FailedBatch {
  files: File[];
  message: string;
}

export interface UploadState {
  running: boolean;
  totalBytes: number;
  sentBytes: number;
  accepted: number;
  rejected: RejectedFile[];
  failed: FailedBatch[];
}

const IDLE: UploadState = {
  running: false,
  totalBytes: 0,
  sentBytes: 0,
  accepted: 0,
  rejected: [],
  failed: [],
};

const sizeOf = (files: File[]) => files.reduce((sum, file) => sum + file.size, 0);

export function useUpload() {
  const client = useQueryClient();
  const router = useRouter();
  const [state, setState] = useState(IDLE);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  const upload = useCallback(
    async (files: File[]) => {
      if (files.length === 0 || controller.current) return;
      const { ready, rejected } = splitOversized(files);
      const active = new AbortController();
      controller.current = active;
      setState({ ...IDLE, running: ready.length > 0, totalBytes: sizeOf(ready), rejected });

      let finishedBytes = 0;
      for (const batch of batchFiles(ready)) {
        const bytes = sizeOf(batch);
        const base = finishedBytes;
        try {
          const result = await uploadBatch(
            batch,
            (fraction) => setState((s) => ({ ...s, sentBytes: base + bytes * fraction })),
            active.signal,
          );
          setState((s) => ({
            ...s,
            accepted: s.accepted + result.accepted.length,
            rejected: [...s.rejected, ...result.rejected],
          }));
          void client.invalidateQueries({ queryKey: ["documents"] });
        } catch (error) {
          if (active.signal.aborted) break;
          redirectIfSignedOut(error, (path) => router.replace(path));
          const message = error instanceof Error ? error.message : "Upload failed.";
          setState((s) => ({ ...s, failed: [...s.failed, { files: batch, message }] }));
        }
        finishedBytes += bytes;
        setState((s) => ({ ...s, sentBytes: finishedBytes }));
      }
      controller.current = null;
      setState((s) => ({ ...s, running: false }));
    },
    [client, router],
  );

  const cancel = useCallback(() => controller.current?.abort(), []);
  const dismiss = useCallback(() => setState(IDLE), []);
  return { state, upload, cancel, dismiss };
}
