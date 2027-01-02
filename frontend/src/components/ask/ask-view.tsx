"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useState } from "react";
import { InvoiceTable } from "@/components/invoices/invoice-table";
import { Button, Empty, Loading, Notice, PageHeading } from "@/components/ui";
import { formatAmount, formatQuantity } from "@/lib/amount";
import { sendJson } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import type { Answer, AnswerPart } from "@/lib/types";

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
  const { answered, kind, understood, parts, without_amount } = answer;
  const [chosen, setChosen] = useState<string | null>(null);
  const part = parts.find(({ currency }) => currency === chosen) ?? parts[0];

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
        ) : !part ? (
          // Invoices can match and still give no figure, when all of them lack the amount.
          <Empty>
            {without_amount === 0
              ? "No invoices match."
              : kind === "list"
                ? "No invoice can be listed."
                : "No figure can be given."}
          </Empty>
        ) : (
          <>
            {parts.length > 1 && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-3 py-2">
                <label className="flex items-center gap-2">
                  <span className="text-muted">Currency</span>
                  <select
                    className="control"
                    value={part.currency ?? ""}
                    onChange={(event) => setChosen(event.target.value)}
                  >
                    {parts.map(({ currency, total_invoices }) => (
                      <option key={currency} value={currency ?? ""}>
                        {currency} ({plural(total_invoices, "invoice")})
                      </option>
                    ))}
                  </select>
                </label>
                <span className="text-muted">
                  Different currencies cannot be compared, so one is shown at a time.
                </span>
              </div>
            )}
            {kind !== "list" && <Figures kind={kind} part={part} />}
          </>
        )}
        {answered && <Caveats kind={kind} part={part} withoutAmount={without_amount} />}
      </section>

      {part && part.invoices.length > 0 && (
        <section aria-label="Invoices" className="border border-line bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
            <h2 className="font-semibold">
              {kind === "list" ? "Invoices" : "Invoices behind this answer"}
            </h2>
            {part.total_invoices > part.invoices.length && (
              <span className="text-muted">
                Showing {part.invoices.length} of {part.total_invoices}
              </span>
            )}
          </div>
          <InvoiceTable invoices={part.invoices} />
        </section>
      )}
    </div>
  );
}

function Figures({ kind, part }: { kind: Answer["kind"]; part: AnswerPart }) {
  const { currency, rows } = part;
  const [only] = rows;
  if (rows.length === 1 && only) {
    return (
      <div className="px-3 py-3 wrap-anywhere">
        {only.label !== null && <p className="font-medium">{groupName(only.label)}</p>}
        <p className="text-3xl font-semibold tabular-nums">
          {kind === "count"
            ? formatQuantity(only.value)
            : `${currency ?? ""} ${formatAmount(only.value, currency)}`.trim()}
        </p>
        {kind !== "count" && (
          <p className="text-muted">from {plural(only.invoices, "invoice")}</p>
        )}
      </div>
    );
  }
  return (
    <table className="data-table">
      <thead>
        <tr>
          <th scope="col">Group</th>
          {kind !== "count" && (
            <th scope="col" className="number">
              Invoices
            </th>
          )}
          <th scope="col" className="number">
            {kind === "count" ? "Invoices" : `Amount (${currency})`}
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => (
          <tr key={index}>
            <td className="wrap-anywhere">{groupName(row.label ?? "All")}</td>
            {kind !== "count" && <td className="number">{row.invoices}</td>}
            <td className="number">
              {kind === "count" ? formatQuantity(row.value) : formatAmount(row.value, currency)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Caveats({
  kind,
  part,
  withoutAmount,
}: {
  kind: Answer["kind"];
  part: AnswerPart | undefined;
  withoutAmount: number;
}) {
  const waiting = part?.needs_review ?? 0;
  const copies = part?.copies ?? 0;
  const notes = [
    // In a list every invoice carries its own mark, and a count does not change with a correction.
    kind === "amount" &&
      waiting > 0 &&
      `${plural(waiting, "invoice")} behind this figure still ${
        waiting === 1 ? "needs" : "need"
      } review, so it may change.`,
    copies > 0 &&
      `${plural(copies, "copy", "copies")} of these invoices ${
        copies === 1 ? "is" : "are"
      } not counted again.`,
    withoutAmount > 0 &&
      `${plural(withoutAmount, "invoice")} left out because the amount or currency is missing.`,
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

/** Months arrive as YYYY-MM. */
function groupName(label: string): string {
  return /^\d{4}-\d{2}$/.test(label) ? formatDate(`${label}-01`).replace(/^1 /, "") : label;
}
