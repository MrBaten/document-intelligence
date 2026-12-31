import { Panel, Tag } from "@/components/ui";
import type { EditableField } from "@/lib/draft";
import { fieldLabel, formatFieldValue } from "@/lib/format";
import type { Issue } from "@/lib/types";
import type { InvoiceEditor } from "./use-invoice-draft";

/** These ask the user to compare a value with the document, so agreeing with it is an answer. */
const CONFIRMABLE = new Set([
  "low_confidence",
  "ungrounded_value",
  "ungrounded_line_items",
  "date_ambiguous",
]);

function focusIssue(issue: Issue) {
  const line = issue.field === "line_items" ? /^Line (\d+)\b/.exec(issue.message)?.[1] : undefined;
  const target =
    (line && document.getElementById(`line-${line}`)) ||
    document.getElementById(`field-${issue.field}`);
  target?.scrollIntoView({ block: "center" });
  target?.focus({ preventScroll: true });
}

export function IssueList({
  issues,
  editor,
  onSelect,
}: {
  issues: Issue[];
  editor: InvoiceEditor;
  onSelect: (field: string) => void;
}) {
  if (issues.length === 0) return null;
  const sorted = [...issues].sort(
    (a, b) => Number(b.severity === "error") - Number(a.severity === "error"),
  );
  const { confirmed } = editor.draft;

  return (
    <Panel title={`Issues (${issues.length})`}>
      <ul className="divide-y divide-line">
        {sorted.map((issue, index) => {
          const field = issue.field as EditableField | null;
          const valueField = field === "line_items" ? "total" : (field ?? "");
          const format = (value: string) =>
            formatFieldValue(valueField, value, editor.base.currency);
          const compared = issue.expected !== null && issue.actual !== null;
          return (
            <li key={index} className="flex gap-3 px-3 py-1.5">
              <span className="w-16 shrink-0">
                <Tag tone={issue.severity === "error" ? "bad" : "warn"}>
                  {issue.severity === "error" ? "Error" : "Warning"}
                </Tag>
              </span>
              <div className="min-w-0 flex-1 wrap-anywhere">
                <p>{issue.message}</p>
                {compared ? (
                  <dl className="flex flex-wrap gap-x-6 tabular-nums">
                    <div className="flex gap-1.5">
                      <dt className="text-muted">Expected</dt>
                      <dd className="font-medium">{format(issue.expected!)}</dd>
                    </div>
                    <div className="flex gap-1.5">
                      <dt className="text-muted">Actual</dt>
                      <dd className="font-medium">{format(issue.actual!)}</dd>
                    </div>
                  </dl>
                ) : (
                  issue.actual !== null && (
                    <p>
                      <span className="text-muted">Actual</span>{" "}
                      <span className="font-medium">{format(issue.actual)}</span>
                    </p>
                  )
                )}
              </div>
              {field && (
                <div className="flex shrink-0 flex-col items-end">
                  <button
                    type="button"
                    className="link"
                    onClick={() => {
                      onSelect(field);
                      focusIssue(issue);
                    }}
                  >
                    {fieldLabel(field)}
                  </button>
                  {CONFIRMABLE.has(issue.code) && (
                    <label className="flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        className="size-4 accent-ink"
                        aria-label={`Confirm ${fieldLabel(field).toLowerCase()}`}
                        checked={confirmed.includes(field)}
                        disabled={editor.save.isPending}
                        onChange={() => editor.toggleConfirmed(field)}
                      />
                      Confirm
                    </label>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
