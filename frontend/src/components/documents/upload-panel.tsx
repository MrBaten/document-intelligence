"use client";

import { type ChangeEvent, type DragEvent, type ReactNode, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { ACCEPTED_EXTENSIONS } from "@/lib/upload";
import { UploadReport } from "./upload-report";
import { useUpload } from "./use-upload";

const carriesFiles = (event: DragEvent) => event.dataTransfer.types.includes("Files");

/** The whole page accepts dropped files, so a near miss does not open the file in the browser. */
export function UploadPanel({ children }: { children: ReactNode }) {
  const { state, upload, cancel, dismiss } = useUpload();
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);

  function drop(event: DragEvent) {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    setOver(false);
    void upload([...event.dataTransfer.files]);
  }

  function pick(event: ChangeEvent<HTMLInputElement>) {
    const files = [...(event.target.files ?? [])];
    event.target.value = "";
    void upload(files);
  }

  return (
    <div
      className="min-h-[80vh]"
      onDragOver={(event) => {
        if (!carriesFiles(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = state.running ? "none" : "copy";
        setOver(!state.running);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={drop}
    >
      <section
        aria-label="Upload"
        className={`mb-4 border border-dashed border-edge ${over ? "bg-marker" : "bg-surface"}`}
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 p-3">
          <Button kind="primary" disabled={state.running} onClick={() => picker.current?.click()}>
            Choose files
          </Button>
          <input
            ref={picker}
            type="file"
            multiple
            hidden
            aria-label="Files to upload"
            accept={ACCEPTED_EXTENSIONS.join(",")}
            onChange={pick}
          />
          <p>
            <span className="hidden sm:inline">or drop them on this page. </span>
            <span className={over ? "" : "text-muted"}>
              PDF, JPG, PNG, TIFF, XLSX, XLS or CSV, up to 200 MB each.
            </span>
          </p>
        </div>
        <UploadReport
          state={state}
          onCancel={cancel}
          onRetry={(files) => void upload(files)}
          onDismiss={dismiss}
        />
      </section>
      {children}
    </div>
  );
}
