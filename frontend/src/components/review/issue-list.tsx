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

/** Open issues first, errors before warnings. The order follows the saved invoice, not the form. */
function byUrgency(a: Issue, b: Issue): number {
  const rank = (issue: Issue) => (issue.accepted ? 2 : 0) + (issue.severity === "error" ? 0 : 1);
  return rank(a) - rank(b);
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
  const open = issues.filter((issue) => !issue.accepted).length;
  return (
    <Panel title={`Issues (${open} open)`}>
      <ul className="divide-y divide-line">
        {[...issues].sort(byUrgency).map((issue) => (
          <IssueRow key={issue.key} issue={issue} editor={editor} onSelect={onSelect} />
        ))}
      </ul>
    </Panel>
  );
}

function IssueRow({
  issue,
  editor,
  onSelect,
}: {
  issue: Issue;
  editor: InvoiceEditor;
  onSelect: (field: string) => void;
}) {
  const field = issue.field as EditableField | null;
  return (
    <li className={`flex gap-3 px-3 py-1.5 ${issue.accepted ? "bg-page text-muted" : ""}`}>
      <span className="w-16 shrink-0">
        {issue.accepted ? (
          <Tag tone="neutral">Accepted</Tag>
        ) : (
          <Tag tone={issue.severity === "error" ? "bad" : "warn"}>
            {issue.severity === "error" ? "Error" : "Warning"}
          </Tag>
        )}
      </span>
      <div className="min-w-0 flex-1 wrap-anywhere">
        <p>{issue.message}</p>
        <IssueValues issue={issue} currency={editor.base.currency} />
      </div>
      <div className="flex shrink-0 flex-col items-end">
        {field && (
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
        )}
        <IssueAnswer issue={issue} field={field} editor={editor} />
      </div>
    </li>
  );
}

function IssueValues({ issue, currency }: { issue: Issue; currency: string | null }) {
  const field = issue.field === "line_items" ? "total" : (issue.field ?? "");
  const values = [
    { label: "Expected", value: issue.expected },
    { label: "Actual", value: issue.actual },
  ];
  if (values.every(({ value }) => value === null)) return null;
  return (
    <dl className="flex flex-wrap gap-x-6 tabular-nums">
      {values.map(
        ({ label, value }) =>
          value !== null && (
            <div key={label} className="flex gap-1.5">
              <dt className="text-muted">{label}</dt>
              <dd className="font-medium">{formatFieldValue(field, value, currency)}</dd>
            </div>
          ),
      )}
    </dl>
  );
}

function IssueAnswer({
  issue,
  field,
  editor,
}: {
  issue: Issue;
  field: EditableField | null;
  editor: InvoiceEditor;
}) {
  const confirms = field !== null && CONFIRMABLE.has(issue.code) && !issue.accepted;
  const { confirmed, accepted } = editor.draft;
  return (
    <label className="flex items-center gap-1.5">
      <input
        type="checkbox"
        className="size-4 accent-ink"
        aria-label={
          confirms ? `Confirm ${fieldLabel(field).toLowerCase()}` : `Accept: ${issue.message}`
        }
        checked={confirms ? confirmed.includes(field) : accepted.includes(issue.key)}
        disabled={editor.save.isPending}
        onChange={() =>
          confirms ? editor.toggleConfirmed(field) : editor.toggleAccepted(issue.key)
        }
      />
      {confirms ? "Confirm" : "Accept"}
    </label>
  );
}
