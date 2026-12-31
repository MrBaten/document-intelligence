import { stageLabel } from "@/lib/format";
import { isActive } from "@/lib/queries";
import type { DocumentRecord } from "@/lib/types";

export function DocumentStage({ document }: { document: DocumentRecord }) {
  const { stage, status } = document;
  if (!stage || !(isActive(status) || status === "failed")) return null;
  return <>{stageLabel(stage)}</>;
}

export function PageProgress({ document }: { document: DocumentRecord }) {
  const { pages_done, pages_total, status } = document;
  if (pages_total === 0) return <span className="text-muted">–</span>;
  if (!isActive(status) && pages_done >= pages_total) return <>{pages_total}</>;
  return (
    <>
      {pages_done} / {pages_total}
      {isActive(status) && (
        <progress
          aria-label={`Pages processed in ${document.filename}`}
          className="mt-0.5 ml-auto block h-1 w-16"
          max={pages_total}
          value={pages_done}
        />
      )}
    </>
  );
}
