import { canonicalAmount, formatAmount } from "@/lib/amount";
import { formatDate } from "@/lib/dates";
import { INVOICE_FIELDS, type InvoiceField } from "@/lib/draft";
import { fieldLabel, formatPercent, isAmountField } from "@/lib/format";
import type { FieldSource, Issue } from "@/lib/types";
import type { InvoiceEditor } from "./use-invoice-draft";

/** Matches the limit below which the API raises a low-confidence issue. */
const LOW_CONFIDENCE = 0.75;

const COLUMNS =
  "grid min-w-0 flex-1 gap-x-3 sm:grid-cols-[7rem_minmax(0,1fr)] xl:grid-cols-[7rem_minmax(0,3fr)_minmax(0,2fr)]";

/** The most serious issue of a field that is still open. */
function openIssue(issues: Issue[], field: string): Issue | undefined {
  const open = issues.filter((issue) => issue.field === field && !issue.accepted);
  return open.find((issue) => issue.severity === "error") ?? open[0];
}

export function FieldList({
  editor,
  selected,
  onSelect,
}: {
  editor: InvoiceEditor;
  selected: string | null;
  onSelect: (field: string) => void;
}) {
  const { base, draft, patch, errors } = editor;
  return (
    <div>
      <div aria-hidden className="flex gap-2 border-l-3 border-l-transparent px-2 py-1 text-muted">
        <div className={COLUMNS}>
          <span>Field</span>
          <span className="max-sm:hidden">Value</span>
          <span className="max-xl:hidden">Evidence</span>
        </div>
        <span className="w-10 text-right">Page</span>
        <span className="w-20 text-right">Confidence</span>
      </div>
      {INVOICE_FIELDS.map((field) => (
        <FieldRow
          key={field}
          field={field}
          value={draft.fields[field]}
          source={base.sources[field]}
          corrected={base.corrected_fields.includes(field)}
          edited={patch !== null && field in patch}
          confirmed={draft.confirmed.includes(field)}
          error={errors[field]}
          issue={openIssue(base.issues, field)}
          selected={selected === field}
          currency={draft.fields.currency}
          readOnly={editor.save.isPending}
          onSelect={onSelect}
          onChange={editor.setField}
        />
      ))}
    </div>
  );
}

function FieldRow({
  field,
  value,
  source,
  corrected,
  edited,
  confirmed,
  error,
  issue,
  selected,
  currency,
  readOnly,
  onSelect,
  onChange,
}: {
  field: InvoiceField;
  value: string;
  source: FieldSource | undefined;
  corrected: boolean;
  edited: boolean;
  confirmed: boolean;
  error: string | undefined;
  issue: Issue | undefined;
  selected: boolean;
  currency: string;
  readOnly: boolean;
  onSelect: (field: string) => void;
  onChange: (field: InvoiceField, value: string) => void;
}) {
  const id = `field-${field}`;
  const amount = isAmountField(field);
  const label = fieldLabel(field);
  const bar = !issue
    ? "border-l-transparent"
    : issue.severity === "error"
      ? "border-l-bad"
      : "border-l-warn";

  return (
    <div
      className={`flex items-start gap-2 border-t border-l-3 border-line px-2 py-1 ${bar} ${
        selected ? "bg-[#fff8d6]" : ""
      }`}
      onClick={() => onSelect(field)}
    >
      <div className={COLUMNS}>
        <label htmlFor={id} className="pt-1.5 font-medium">
          {label}
        </label>
        <div className="min-w-0">
          <input
            id={id}
            className={`control w-full scroll-mt-[48vh] scroll-mb-20 lg:scroll-mt-4 ${
              amount ? "control-number" : ""
            } ${edited && !confirmed ? "font-semibold" : ""}`}
            type={field === "invoice_date" ? "date" : "text"}
            inputMode={amount ? "decimal" : undefined}
            autoComplete="off"
            spellCheck={false}
            maxLength={field === "currency" ? 3 : undefined}
            value={value}
            readOnly={readOnly}
            aria-invalid={error ? true : undefined}
            aria-describedby={`${error ? `${id}-error ` : ""}${id}-evidence`}
            onFocus={() => onSelect(field)}
            onChange={(event) => onChange(field, event.target.value)}
            onBlur={() => {
              if (amount && canonicalAmount(value) !== null) {
                onChange(field, formatAmount(value, currency));
              }
              if (field === "currency") onChange(field, value.toUpperCase());
            }}
          />
          {error && (
            <p id={`${id}-error`} className="text-bad">
              {error}
            </p>
          )}
          {field === "invoice_date" && value && (
            <p className="px-2 text-muted tabular-nums">{formatDate(value)}</p>
          )}
        </div>
        <p
          id={`${id}-evidence`}
          className="min-w-0 text-table text-muted wrap-anywhere sm:max-xl:col-start-2 xl:pt-1.5"
        >
          {source?.evidence ? (
            <>
              <span className="sr-only">Evidence: </span>“{source.evidence}”
            </>
          ) : (
            value && !corrected && "None recorded"
          )}
        </p>
      </div>
      <div className="w-10 pt-1.5 text-right tabular-nums">
        {source?.page ? (
          <button
            type="button"
            className="link"
            aria-label={`Show page ${source.page} for ${label}`}
            onClick={() => onSelect(field)}
          >
            {source.page}
          </button>
        ) : (
          <span className="text-muted">–</span>
        )}
      </div>
      <div className="w-20 pt-1.5 text-right tabular-nums">
        {confirmed ? (
          "Confirmed"
        ) : (
          <Confidence source={source} corrected={corrected} edited={edited} />
        )}
      </div>
    </div>
  );
}

function Confidence({
  source,
  corrected,
  edited,
}: {
  source: FieldSource | undefined;
  corrected: boolean;
  edited: boolean;
}) {
  if (edited) return <span>Edited</span>;
  if (corrected) return <span>Confirmed</span>;
  if (!source) return <span className="text-muted">–</span>;
  const low = source.confidence < LOW_CONFIDENCE;
  return (
    <>
      <span className={low ? "font-medium text-warn" : ""}>{formatPercent(source.confidence)}</span>
      {!source.grounded && source.evidence && (
        <span className="block text-xs text-warn">Not in text</span>
      )}
    </>
  );
}
