import { Button, Notice } from "@/components/ui";
import type { UploadState } from "./use-upload";

const files = (count: number) => `${count} ${count === 1 ? "file" : "files"}`;

export function UploadReport({
  state,
  onCancel,
  onRetry,
  onDismiss,
}: {
  state: UploadState;
  onCancel: () => void;
  onRetry: (files: File[]) => void;
  onDismiss: () => void;
}) {
  const { running, totalBytes, sentBytes, accepted, rejected, failed } = state;
  if (!running && accepted === 0 && rejected.length === 0 && failed.length === 0) return null;

  const percent = totalBytes > 0 ? Math.floor((sentBytes / totalBytes) * 100) : 100;
  const failedFiles = failed.flatMap((batch) => batch.files);

  return (
    <div className="space-y-2 border-t border-line p-3">
      {running && (
        <div className="flex items-center gap-3">
          <label htmlFor="upload-progress" className="whitespace-nowrap tabular-nums">
            {percent < 100 ? `Uploading ${percent}%` : "Checking files"}
          </label>
          <progress
            id="upload-progress"
            className="h-2 min-w-0 flex-1"
            max={100}
            value={percent}
          />
          <Button onClick={onCancel}>Cancel</Button>
        </div>
      )}
      {accepted > 0 && <Notice tone="ok">{files(accepted)} uploaded.</Notice>}
      {rejected.length > 0 && (
        <Notice tone="bad">
          <p className="font-medium">{files(rejected.length)} not accepted</p>
          <ul className="mt-1 max-h-48 space-y-0.5 overflow-y-auto">
            {rejected.map((file, index) => (
              <li key={index} className="wrap-anywhere">
                <span className="font-medium">{file.filename}</span>: {file.message}
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {failed.length > 0 && (
        <Notice
          tone="bad"
          action={
            <Button disabled={running} onClick={() => onRetry(failedFiles)}>
              Upload again
            </Button>
          }
        >
          <p className="font-medium">{files(failedFiles.length)} not uploaded</p>
          <ul className="mt-1 max-h-48 space-y-0.5 overflow-y-auto">
            {failed.map((batch, index) => (
              <li key={index} className="wrap-anywhere">
                <span className="font-medium">{batch.files.map((f) => f.name).join(", ")}</span>:{" "}
                {batch.message}
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {!running && (
        <button type="button" className="link" onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}
