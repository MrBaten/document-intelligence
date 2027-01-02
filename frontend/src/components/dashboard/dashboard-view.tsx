"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { ReactNode } from "react";
import { Empty, LoadError, Loading, PageHeading, Panel, Tag } from "@/components/ui";
import { formatAmount } from "@/lib/amount";
import { queryString } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { issueLabel } from "@/lib/format";
import { dashboard } from "@/lib/queries";
import type { CurrencyTotals, Dashboard, TotalRow } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";

const REFRESH_MS = 2000;

/** At most four decimals. A real cost is never shown as nothing. */
function aiCost(value: string): string {
  const cost = Number(value);
  if (cost > 0 && cost < 0.0001) return "under USD 0.0001";
  return `USD ${formatAmount(cost.toFixed(4), "USD")}`;
}

const inProgress = (data: Dashboard) =>
  data.documents.queued + data.documents.processing;

const invoiceCount = (count: number) =>
  `${count} ${count === 1 ? "invoice" : "invoices"}`;

/** YYYY-MM as "Mar 2026". */
const monthLabel = (month: string) =>
  formatDate(`${month}-01`).replace(/^1 /, "");

export function DashboardView() {
  const { params, update } = useUrlState();
  const query = useQuery({
    ...dashboard,
    refetchInterval: ({ state }) =>
      state.data && inProgress(state.data) ? REFRESH_MS : false,
  });
  const data = query.data;
  const current =
    data?.currencies.find(
      (entry) => entry.currency === params.get("currency"),
    ) ?? data?.currencies[0];

  return (
    <>
      <PageHeading title="Dashboard">
        {data && current && data.currencies.length > 1 && (
          <label className="flex items-center gap-2">
            <span className="text-muted">Currency</span>
            <select
              className="control"
              value={current.currency}
              onChange={(event) => update({ currency: event.target.value })}
            >
              {data.currencies.map(({ currency }) => (
                <option key={currency}>{currency}</option>
              ))}
            </select>
          </label>
        )}
      </PageHeading>
      {query.isPending ? (
        <Loading what="dashboard" />
      ) : query.isError && !query.data ? (
        <LoadError error={query.error} retry={() => void query.refetch()} />
      ) : (
        <Figures data={query.data} current={current} />
      )}
    </>
  );
}

function Figures({
  data,
  current,
}: {
  data: Dashboard;
  current: CurrencyTotals | undefined;
}) {
  const documents = Object.values(data.documents).reduce(
    (sum, count) => sum + count,
    0,
  );
  if (documents === 0) {
    return (
      <Panel>
        <Empty>
          No documents yet.{" "}
          <Link className="link" href="/documents">
            Upload documents
          </Link>
        </Empty>
      </Panel>
    );
  }

  const processing = inProgress(data);
  return (
    <div className="space-y-3">
      {processing > 0 && (
        <p role="status" className="text-muted">
          {processing === 1 ? "1 document is" : `${processing} documents are`}{" "}
          still being processed. The figures update by themselves.
        </p>
      )}
      <dl className="grid grid-cols-2 gap-px border border-line bg-line sm:grid-cols-3 lg:grid-cols-5">
        <Figure label="Documents">{documents}</Figure>
        <Figure label="Invoices" href="/invoices">
          {data.invoices}
        </Figure>
        <Figure label="Needs review" href="/invoices?needs_review=true">
          {data.needs_review}
        </Figure>
        <Figure label="Failed documents" href="/documents?status=failed">
          {data.documents.failed}
        </Figure>
        <Figure label="AI cost">{aiCost(data.ai_cost_usd)}</Figure>
      </dl>

      {(data.needs_review > 0 ||
        data.copies > 0 ||
        data.without_amount > 0) && (
        <ul className="text-muted">
          {data.needs_review > 0 && current && (
            <li>Amounts may include invoices that still need review.</li>
          )}
          {data.copies > 0 && (
            <li>
              {data.copies === 1
                ? "1 stored invoice repeats another one and is left out of the amounts."
                : `${data.copies} stored invoices repeat others and are left out of the amounts.`}
            </li>
          )}
          {data.without_amount > 0 && (
            <li>
              {invoiceCount(data.without_amount)}{" "}
              {data.without_amount === 1 ? "has" : "have"} no total or currency
              and {data.without_amount === 1 ? "is" : "are"} in no amount.
            </li>
          )}
        </ul>
      )}

      {current ? (
        <>
          <Panel title={`Total in ${current.currency}`}>
            <p className="px-3 py-3">
              <span className="text-2xl font-semibold tabular-nums wrap-anywhere">
                {current.currency}{" "}
                {formatAmount(current.total, current.currency)}
              </span>{" "}
              <span className="text-muted">
                from {invoiceCount(current.invoices)}
              </span>
            </p>
          </Panel>
          <div className="grid items-start gap-3 lg:grid-cols-2">
            <Breakdown
              title="Top suppliers"
              column="Supplier"
              rows={current.suppliers}
              totals={current}
              empty="No supplier names on these invoices."
              label={(row) => (
                <Link
                  className="link"
                  href={`/invoices${queryString({ supplier: row.label, currency: current.currency })}`}
                >
                  {row.label}
                </Link>
              )}
              note={data.copies > 0 ? "The list behind a supplier also shows the copies." : ""}
            />
            <Breakdown
              title="Spending by month"
              column="Month"
              rows={current.months}
              totals={current}
              empty="No invoice dates on these invoices."
              label={(row) => monthLabel(row.label)}
              note="Months without invoices are not listed."
            />
          </div>
        </>
      ) : (
        <Panel>
          <Empty>No invoice has both a total and a currency yet.</Empty>
        </Panel>
      )}

      <Panel title="Problems found in invoices">
        {data.issues.length === 0 ? (
          <Empty>No open problems.</Empty>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Problem</th>
                <th scope="col">Kind</th>
                <th scope="col" className="number">
                  Invoices
                </th>
              </tr>
            </thead>
            <tbody>
              {data.issues.map((issue) => (
                <tr key={`${issue.code} ${issue.severity}`}>
                  <td className="w-full wrap-anywhere">{issueLabel(issue.code)}</td>
                  <td>
                    <Tag tone={issue.severity === "error" ? "bad" : "warn"}>
                      {issue.severity === "error" ? "Error" : "Warning"}
                    </Tag>
                  </td>
                  <td className="number">{issue.invoices}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}

function Figure({
  label,
  href,
  children,
}: {
  label: string;
  href?: string;
  children: ReactNode;
}) {
  return (
    <div className="bg-surface px-3 py-2 max-lg:last:col-span-2">
      <dt className="text-muted">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums wrap-anywhere">
        {href ? (
          <Link className="link" href={href}>
            {children}
          </Link>
        ) : (
          children
        )}
      </dd>
    </div>
  );
}

function Breakdown({
  title,
  column,
  rows,
  totals,
  label,
  empty,
  note,
}: {
  title: string;
  column: string;
  rows: TotalRow[];
  totals: CurrencyTotals;
  label: (row: TotalRow) => ReactNode;
  empty: string;
  note: string;
}) {
  const largest = Math.max(0, ...rows.map((row) => Number(row.total)));
  const covered = rows.reduce((sum, row) => sum + row.invoices, 0);
  return (
    <Panel title={title}>
      {rows.length === 0 ? (
        <Empty>{empty}</Empty>
      ) : (
        <>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{column}</th>
                <th scope="col" className="number">
                  Invoices
                </th>
                <th scope="col" className="number">
                  Amount ({totals.currency})
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.label}>
                  <td className="w-full wrap-anywhere">
                    {label(row)}
                    {Number(row.total) > 0 && (
                      <div
                        aria-hidden="true"
                        data-testid="bar"
                        className="mt-1 h-1.5 rounded-r-[3px] bg-busy"
                        style={{
                          width: `${(Number(row.total) / largest) * 100}%`,
                        }}
                      />
                    )}
                  </td>
                  <td className="number">{row.invoices}</td>
                  <td className="number">
                    {formatAmount(row.total, totals.currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {(covered < totals.invoices || note) && (
            <p className="border-t border-line px-3 py-2 text-muted">
              {covered < totals.invoices &&
                `Shows ${covered} of ${invoiceCount(totals.invoices)}. `}
              {note}
            </p>
          )}
        </>
      )}
    </Panel>
  );
}
