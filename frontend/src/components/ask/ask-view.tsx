"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { InvoiceTable } from "@/components/invoices/invoice-table";
import { Button, Empty, Loading, Notice, PageHeading } from "@/components/ui";
import { formatAmount, formatQuantity } from "@/lib/amount";
import { sendJson } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import type { Answer, AnswerRow } from "@/lib/types";

const EXAMPLES = [
  "Which supplier cost us the most?",
  "Spending by month",
  "Show the five largest invoices",
  "How many invoices need review?",
];

export function AskView() {
  const [question, setQuestion] = useState("");
  const answer = useMutation({
    mutationFn: (asked: string) => sendJson<Answer>("POST", "/questions", { question: asked }),
  });

  function ask(asked: string) {
    setQuestion(asked);
    if (!answer.isPending) answer.mutate(asked.trim());
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    ask(question);
  }

  return (
    <>
      <PageHeading title="Ask" />
      <section aria-label="Your question" className="mb-4 border border-line bg-surface p-3">
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          <label className="min-w-0 flex-1 basis-60 sm:max-w-xl">
            <span className="mb-1 block text-muted">Question about your invoices</span>
            <input
              className="control w-full"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              minLength={3}
              pattern="\s*\S.+\S\s*"
              title="At least 3 characters, not counting spaces at the ends"
              maxLength={300}
              required
            />
          </label>
          <Button type="submit" kind="primary" disabled={answer.isPending}>
            Ask
          </Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <Button
              key={example}
              className="h-auto! min-h-8 py-1 text-left whitespace-normal!"
              disabled={answer.isPending}
              onClick={() => ask(example)}
            >
              {example}
            </Button>
          ))}
        </div>
        <p className="mt-3 text-muted">
          The AI only reads the question. The figures come from the stored invoices.
        </p>
      </section>

      <div aria-live="polite">
        {answer.isPending ? (
          <Loading what="the answer" />
        ) : answer.isError ? (
          <Notice tone="bad">{answer.error.message}</Notice>
        ) : (
          answer.data && <Result question={answer.variables} answer={answer.data} />
        )}
      </div>
    </>
  );
}

function Result({ question, answer }: { question: string; answer: Answer }) {
  const { answered, kind, understood, rows, invoices, total_invoices } = answer;
  const nothing = rows.length === 0 && invoices.length === 0;
  const perCurrency = new Map<string | null, AnswerRow[]>();
  for (const row of rows) {
    perCurrency.set(row.currency, [...(perCurrency.get(row.currency) ?? []), row]);
  }
  const single = [...perCurrency.values()].every((group) => group.length === 1);

  return (
    <div className="space-y-3">
      <section aria-label="Answer" className="border border-line bg-surface">
        <div className="border-b border-line px-3 py-2 wrap-anywhere">
          <h2 className="font-semibold">{question}</h2>
          {understood.length > 0 && (
            <p className="text-muted">Looked up: {understood.join(", ")}</p>
          )}
        </div>
        {!answered ? (
          <div className="px-3 py-3">
            <p>This cannot be answered from the stored invoice fields.</p>
            <p className="mt-1">
              You can ask about supplier, customer, invoice number, date, currency, amounts and
              review state.
            </p>
            <p className="mt-1">
              To find words inside documents, use{" "}
              <Link className="link" href="/search">
                Search
              </Link>
              .
            </p>
          </div>
        ) : nothing ? (
          // Invoices can match and still give no figure, when all of them lack the amount.
          <Empty>
            {answer.without_amount === 0
              ? "No invoices match."
              : kind === "list"
                ? "No invoice can be listed."
                : "No figure can be given."}
          </Empty>
        ) : kind === "list" ? null : single ? (
          <div className="flex flex-wrap gap-x-10 gap-y-3 px-3 py-3">
            {rows.map((row) => (
              <div key={row.currency} className="min-w-0 wrap-anywhere">
                {row.label !== null && <p className="font-medium">{groupName(row.label)}</p>}
                <p className="text-3xl font-semibold tabular-nums">{figure(kind, row)}</p>
                {kind !== "count" && (
                  <p className="text-muted">from {plural(row.invoices, "invoice")}</p>
                )}
              </div>
            ))}
          </div>
        ) : (
          [...perCurrency].map(([currency, group]) => (
            <table key={currency} className="data-table">
              {currency && (
                <caption className="px-3 pt-2 text-left font-semibold">{currency}</caption>
              )}
              <thead>
                <tr>
                  <th scope="col">Group</th>
                  {kind !== "count" && (
                    <th scope="col" className="number">
                      Invoices
                    </th>
                  )}
                  <th scope="col" className="number">
                    {kind === "count" ? "Count" : "Amount"}
                  </th>
                </tr>
              </thead>
              <tbody>
                {group.map((row, index) => (
                  <tr key={index}>
                    <td className="wrap-anywhere">{groupName(row.label ?? "All")}</td>
                    {kind !== "count" && <td className="number">{row.invoices}</td>}
                    <td className="number">
                      {kind === "count"
                        ? formatQuantity(row.value)
                        : formatAmount(row.value, row.currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))
        )}
        {answered && <Caveats answer={answer} />}
      </section>

      {answered && invoices.length > 0 && (
        <section aria-label="Invoices" className="border border-line bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
            <h2 className="font-semibold">
              {kind === "list" ? "Invoices" : "Invoices behind this answer"}
            </h2>
            {total_invoices > invoices.length && (
              <span className="text-muted">
                Showing {invoices.length} of {total_invoices}
              </span>
            )}
          </div>
          <InvoiceTable invoices={invoices} />
        </section>
      )}
    </div>
  );
}

function Caveats({ answer }: { answer: Answer }) {
  const { kind, needs_review, copies, without_amount } = answer;
  const notes = [
    needs_review > 0 &&
      `${needs_review} of these invoices still ${
        needs_review === 1 ? "needs" : "need"
      } review, so the ${kind === "list" ? "list" : "figure"} may change.`,
    copies > 0 && `${plural(copies, "copy", "copies")} counted once.`,
    without_amount > 0 &&
      `${plural(without_amount, "invoice")} left out because the amount or currency is missing.`,
  ].filter((note) => note !== false);

  if (notes.length === 0) return null;
  return (
    <ul className="space-y-1 border-t border-line p-3">
      {notes.map((note) => (
        <li key={note}>
          <Notice tone="warn">{note}</Notice>
        </li>
      ))}
    </ul>
  );
}

function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

function figure(kind: Answer["kind"], { value, currency }: AnswerRow): string {
  if (kind === "count") return formatQuantity(value);
  return `${currency ?? ""} ${formatAmount(value, currency)}`.trim();
}

/** Months arrive as YYYY-MM. */
function groupName(label: string): string {
  return /^\d{4}-\d{2}$/.test(label) ? formatDate(`${label}-01`).replace(/^1 /, "") : label;
}
