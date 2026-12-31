import { Button, Notice } from "@/components/ui";
import { fieldLabel, formatFieldValue } from "@/lib/format";
import type { InvoiceEditor } from "./use-invoice-draft";

export function ConflictNotice({ editor }: { editor: InvoiceEditor }) {
  const { changedElsewhere, conflicts, loadLatest } = editor;
  if (!changedElsewhere && conflicts.length === 0) return null;
  return (
    <div className="mb-2 max-h-60 space-y-2 overflow-y-auto">
      {changedElsewhere && (
        <Notice
          tone="warn"
          action={
            <Button disabled={loadLatest.isPending} onClick={() => loadLatest.mutate()}>
              Load latest version
            </Button>
          }
        >
          <p className="font-medium">Someone else saved this invoice after you opened it.</p>
          <p>Load the latest version to continue. Your changes are kept.</p>
          {loadLatest.isError && <p className="text-bad">{loadLatest.error.message}</p>}
        </Notice>
      )}
      {conflicts.length > 0 && (
        <Notice tone="warn">
          <p className="font-medium">You both changed these values. Yours are in the form.</p>
          <ul className="mt-1 space-y-1">
            {conflicts.map(({ field, latest }) => (
              <li key={field} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="wrap-anywhere">
                  {fieldLabel(field)}: the other person saved{" "}
                  <strong>
                    {latest === null
                      ? "no value"
                      : formatFieldValue(field, latest, editor.base.currency)}
                  </strong>
                </span>
                <button type="button" className="link" onClick={() => editor.takeLatest(field)}>
                  Use theirs
                </button>
                <button type="button" className="link" onClick={() => editor.keepMine(field)}>
                  Keep mine
                </button>
              </li>
            ))}
          </ul>
        </Notice>
      )}
    </div>
  );
}
