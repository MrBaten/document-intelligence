import { Empty, Panel } from "@/components/ui";
import { formatTimestamp } from "@/lib/dates";
import { fieldLabel, formatFieldValue } from "@/lib/format";
import type { Correction } from "@/lib/types";

function Value({
  field,
  value,
  currency,
}: {
  field: string;
  value: string | null;
  currency: string | null;
}) {
  if (value === null || value === "") return <span className="text-muted">Empty</span>;
  return <>{formatFieldValue(field, value, currency)}</>;
}

export function CorrectionHistory({
  corrections,
  currency,
}: {
  corrections: Correction[];
  currency: string | null;
}) {
  const newestFirst = [...corrections].sort((a, b) => b.created_at.localeCompare(a.created_at));
  return (
    <Panel title="Correction history">
      {newestFirst.length === 0 ? (
        <Empty>No corrections yet.</Empty>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Before</th>
              <th scope="col">After</th>
              <th scope="col" className="number">
                Time
              </th>
            </tr>
          </thead>
          <tbody>
            {newestFirst.map((correction, index) => (
              <tr key={index}>
                <td>{fieldLabel(correction.field)}</td>
                <td className="wrap-anywhere">
                  <Value field={correction.field} value={correction.old_value} currency={currency} />
                </td>
                <td className="wrap-anywhere">
                  <Value field={correction.field} value={correction.new_value} currency={currency} />
                </td>
                <td className="text-right tabular-nums">{formatTimestamp(correction.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
