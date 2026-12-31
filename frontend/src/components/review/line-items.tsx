import { type MouseEvent, memo, useState } from "react";
import { Button, Empty, Panel } from "@/components/ui";
import { canonicalAmount, formatAmount, formatQuantity, sumAmounts } from "@/lib/amount";
import type { DraftLine, LineField } from "@/lib/draft";
import type { InvoiceEditor } from "./use-invoice-draft";

const FIRST_LINES = 100;
const NUMBERS = [
  { field: "quantity", label: "Quantity", width: "w-20" },
  { field: "unit_price", label: "Unit price", width: "w-26" },
  { field: "amount", label: "Amount", width: "w-28" },
] as const;

export function LineItems({ editor }: { editor: InvoiceEditor }) {
  const { draft, errors, save, setLine, removeLine } = editor;
  const [showAll, setShowAll] = useState(false);
  const [added, setAdded] = useState<string | null>(null);
  const lines = showAll ? draft.lines : draft.lines.slice(0, FIRST_LINES);
  const sum = sumAmounts(draft.lines.map((line) => line.amount.trim()).filter(Boolean));

  function add(event: MouseEvent) {
    event.preventDefault();
    setShowAll(true);
    setAdded(editor.addLine().key);
  }

  return (
    <Panel
      title="Line items"
      aside={
        <Button disabled={save.isPending} onClick={add}>
          Add line
        </Button>
      }
    >
      <div id="field-line_items" tabIndex={-1} className="scroll-mt-[48vh] lg:scroll-mt-4">
        {lines.length === 0 ? (
          <Empty>No line items.</Empty>
        ) : (
          <div className="relative overflow-x-auto">
            <table className="data-table min-w-[34rem]">
              <thead>
                <tr>
                  <th scope="col" className="number">
                    <span className="sr-only">Line</span>
                  </th>
                  <th scope="col">Description</th>
                  {NUMBERS.map(({ field, label }) => (
                    <th key={field} scope="col" className="number">
                      {label}
                    </th>
                  ))}
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line, index) => (
                  <LineRow
                    key={line.key}
                    line={line}
                    number={index + 1}
                    invalid={NUMBERS.filter(({ field }) => errors[`${line.key}.${field}`])
                      .map(({ field }) => field)
                      .join()}
                    currency={draft.fields.currency}
                    readOnly={save.isPending}
                    focusOnMount={line.key === added}
                    onChange={setLine}
                    onRemove={removeLine}
                  />
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t border-edge">
                  <td colSpan={4} className="number text-muted">
                    Sum of amounts
                  </td>
                  <td className="number pr-[15px]! font-medium">
                    {sum === null ? "–" : formatAmount(sum, draft.fields.currency)}
                  </td>
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
        )}
        {lines.length < draft.lines.length && (
          <div className="border-t border-line p-3">
            <Button onClick={() => setShowAll(true)}>Show all {draft.lines.length} lines</Button>
          </div>
        )}
      </div>
    </Panel>
  );
}

const LineRow = memo(function LineRow({
  line,
  number,
  invalid,
  currency,
  readOnly,
  focusOnMount,
  onChange,
  onRemove,
}: {
  line: DraftLine;
  number: number;
  invalid: string;
  currency: string;
  readOnly: boolean;
  focusOnMount: boolean;
  onChange: (key: string, field: LineField, value: string) => void;
  onRemove: (key: string) => void;
}) {
  const invalidFields = invalid.split(",");

  function tidy(field: LineField) {
    const value = line[field];
    if (canonicalAmount(value) === null) return;
    const tidied = field === "quantity" ? formatQuantity(value) : formatAmount(value, currency);
    onChange(line.key, field, tidied);
  }

  return (
    <tr>
      <td className="number pt-2.5! pr-0! text-muted">{number}</td>
      <td className="w-full px-1.5!">
        <input
          id={`line-${number}`}
          className="control w-full min-w-32"
          aria-label={`Line ${number} description`}
          autoComplete="off"
          autoFocus={focusOnMount}
          value={line.description}
          readOnly={readOnly}
          onChange={(event) => onChange(line.key, "description", event.target.value)}
        />
      </td>
      {NUMBERS.map(({ field, label, width }) => {
        const bad = invalidFields.includes(field);
        return (
          <td key={field} className="px-1.5!">
            <input
              className={`control control-number ${width}`}
              aria-label={`Line ${number} ${label.toLowerCase()}`}
              aria-invalid={bad || undefined}
              title={bad ? "Enter a number such as 1250.00, with at most 4 decimals." : undefined}
              inputMode="decimal"
              autoComplete="off"
              value={line[field]}
              readOnly={readOnly}
              onChange={(event) => onChange(line.key, field, event.target.value)}
              onBlur={() => tidy(field)}
            />
          </td>
        );
      })}
      <td className="pt-2.5!">
        <button
          type="button"
          className="link"
          aria-label={`Remove line ${number}`}
          disabled={readOnly}
          onClick={() => onRemove(line.key)}
        >
          Remove
        </button>
      </td>
    </tr>
  );
});
