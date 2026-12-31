import { API_BASE, ApiError, errorMessage, parseJson } from "./api";
import type { RejectedFile, UploadResult } from "./types";

export const ACCEPTED_EXTENSIONS = [
  ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv",
];
export const MAX_FILE_BYTES = 200 * 1024 * 1024;
export const MAX_FILES_PER_REQUEST = 50;
const TARGET_REQUEST_BYTES = 64 * 1024 * 1024;

/** Stops files that the server is certain to refuse before they are sent. */
export function splitOversized(files: File[]): { ready: File[]; rejected: RejectedFile[] } {
  const ready: File[] = [];
  const rejected: RejectedFile[] = [];
  for (const file of files) {
    if (file.size > MAX_FILE_BYTES) {
      rejected.push({
        filename: file.name,
        code: "too_large",
        message: "The file is larger than 200 MB.",
      });
    } else {
      ready.push(file);
    }
  }
  return { ready, rejected };
}

/**
 * Groups files into requests. Small files travel together and a large one goes alone, so one
 * dropped connection does not lose the whole selection.
 */
export function batchFiles(files: File[]): File[][] {
  const batches: File[][] = [];
  let current: File[] = [];
  let bytes = 0;
  for (const file of files) {
    const full = current.length >= MAX_FILES_PER_REQUEST;
    if (current.length > 0 && (full || bytes + file.size > TARGET_REQUEST_BYTES)) {
      batches.push(current);
      current = [];
      bytes = 0;
    }
    current.push(file);
    bytes += file.size;
  }
  if (current.length > 0) batches.push(current);
  return batches;
}

/** Uses XMLHttpRequest because fetch does not report upload progress. */
export function uploadBatch(
  files: File[],
  onProgress: (fraction: number) => void,
  signal: AbortSignal,
): Promise<UploadResult> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const file of files) form.append("files", file, file.name);

    const request = new XMLHttpRequest();
    request.open("POST", `${API_BASE}/documents`);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress(event.loaded / event.total);
    };
    request.onload = () => {
      const body = parseJson(request.responseText);
      if (request.status >= 200 && request.status < 300 && body) resolve(body as UploadResult);
      else reject(new ApiError(request.status, errorMessage(request.status, body)));
    };
    request.onerror = () => reject(new ApiError(0, errorMessage(0, undefined)));
    request.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    signal.addEventListener("abort", () => request.abort(), { once: true });
    request.send(form);
  });
}
