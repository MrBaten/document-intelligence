import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { AskView } from "@/components/ask/ask-view";
import type { Answer } from "@/lib/types";
import { makeInvoice, renderPage, stubApi } from "./helpers";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));

function makeAnswer(changes: Partial<Answer> = {}): Answer {
  return {
    answered: true,
    kind: "amount",
    understood: ["Sum of total"],
    rows: [{ label: null, currency: "GBP", value: "1440.5", invoices: 1 }],
    invoices: [makeInvoice({ needs_review: false })],
    total_invoices: 1,
    needs_review: 0,
    copies: 0,
    without_amount: 0,
    ...changes,
  };
}

const input = () => screen.getByLabelText("Question about your invoices");

async function askFor(changes: Partial<Answer>) {
  stubApi(() => ({ body: makeAnswer(changes) }));
  renderPage(<AskView />);
  await userEvent.type(input(), "What did we spend?{Enter}");
  return screen.findByRole("region", { name: "Answer" });
}

it("sends nothing until a question is submitted", async () => {
  const requests = stubApi(() => ({ body: makeAnswer() }));
  renderPage(<AskView />);
  await userEvent.type(input(), "What did we spend?");
  expect(requests).toEqual([]);
});

it("fills in and submits an example question", async () => {
  const requests = stubApi(() => ({ body: makeAnswer() }));
  renderPage(<AskView />);
  await userEvent.click(screen.getByRole("button", { name: "Spending by month" }));
  await screen.findByRole("region", { name: "Answer" });
  expect(input()).toHaveValue("Spending by month");
  expect(requests).toEqual([
    {
      method: "POST",
      path: "/api/v1/questions",
      body: { question: "Spending by month" },
    },
  ]);
});

it("shows one figure for each currency and never adds them", async () => {
  const region = await askFor({
    understood: ["Sum of total", "currency GBP"],
    rows: [
      {
        label: null,
        currency: "GBP",
        value: "12345678901234.5678",
        invoices: 2,
      },
      { label: null, currency: "JPY", value: "900", invoices: 1 },
    ],
  });
  expect(within(region).getByText("GBP 12,345,678,901,234.5678")).toBeInTheDocument();
  expect(within(region).getByText("JPY 900")).toBeInTheDocument();
  expect(within(region).getByText("from 2 invoices")).toBeInTheDocument();
  expect(within(region).getByText("from 1 invoice")).toBeInTheDocument();
  expect(region).toHaveTextContent("What did we spend?Looked up: Sum of total, currency GBP");
  expect(within(region).queryByRole("table")).not.toBeInTheDocument();
});

it("shows several groups as a table in the order received", async () => {
  const region = await askFor({
    rows: [
      { label: "2026-03", currency: "GBP", value: "20", invoices: 2 },
      { label: "2026-01", currency: "GBP", value: "10", invoices: 1 },
    ],
    total_invoices: 3,
  });
  const rows = within(region).getAllByRole("row").slice(1);
  expect(rows.map((row) => row.textContent)).toEqual(["Mar 2026220.00", "Jan 2026110.00"]);
  expect(screen.getByText("Showing 1 of 3")).toBeInTheDocument();
});

it("shows a count as a whole number", async () => {
  const region = await askFor({
    kind: "count",
    rows: [{ label: null, currency: null, value: "7", invoices: 7 }],
  });
  expect(within(region).getByText("7")).toBeInTheDocument();
});

it("shows only invoices for a list", async () => {
  const region = await askFor({ kind: "list", rows: [] });
  expect(region).not.toHaveTextContent("No invoices match");
  expect(screen.getByRole("heading", { name: "Invoices" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "A-100" })).toBeInTheDocument();
});

it("says when a question cannot be answered", async () => {
  const region = await askFor({
    answered: false,
    understood: [],
    rows: [],
    invoices: [],
  });
  expect(region).toHaveTextContent("cannot be answered from the stored invoice fields");
  expect(within(region).getByRole("link", { name: "Search" })).toHaveAttribute("href", "/search");
});

it("shows no zero when nothing is found", async () => {
  const region = await askFor({
    kind: "count",
    rows: [],
    invoices: [],
    total_invoices: 0,
  });
  expect(region).toHaveTextContent("No invoices match.");
  expect(region).not.toHaveTextContent("0");
});

it("does not say nothing matches when matching invoices lack an amount", async () => {
  const region = await askFor({
    rows: [],
    invoices: [],
    total_invoices: 0,
    without_amount: 2,
  });
  expect(region).not.toHaveTextContent("No invoices match");
  expect(region).toHaveTextContent("2 invoices left out");
});

it.each([
  [
    1,
    [
      "1 of these invoices still needs review, so the figure may change.",
      "1 copy counted once.",
      "1 invoice left out because the amount or currency is missing.",
    ],
  ],
  [
    2,
    [
      "2 of these invoices still need review, so the figure may change.",
      "2 copies counted once.",
      "2 invoices left out because the amount or currency is missing.",
    ],
  ],
])("words the notes for %i", async (count, notes) => {
  await askFor({ needs_review: count, copies: count, without_amount: count });
  for (const note of notes) expect(screen.getByText(note)).toBeInTheDocument();
});

it("shows the server's message and keeps the question", async () => {
  const requests = stubApi(() => ({
    status: 503,
    body: { detail: "The AI service failed." },
  }));
  renderPage(<AskView />);
  await userEvent.type(input(), "What did we spend?{Enter}");
  expect(await screen.findByRole("alert")).toHaveTextContent("The AI service failed.");
  expect(input()).toHaveValue("What did we spend?");
  expect(requests).toHaveLength(1);
});

it("removes the old answer while a new question is waiting", async () => {
  stubApi(() => ({ body: makeAnswer() }));
  renderPage(<AskView />);
  await userEvent.type(input(), "What did we spend?{Enter}");
  await screen.findByText("GBP 1,440.50");
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  await userEvent.click(screen.getByRole("button", { name: "Spending by month" }));
  expect(await screen.findByText("Loading the answer")).toBeInTheDocument();
  expect(screen.queryByText("GBP 1,440.50")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ask" })).toBeDisabled();
});

it("shows each count once in a table of counts", async () => {
  const region = await askFor({
    kind: "count",
    rows: [
      { label: "Acme", currency: null, value: "4", invoices: 4 },
      { label: "Birch", currency: null, value: "2", invoices: 2 },
    ],
  });
  const rows = within(region).getAllByRole("row");
  expect(rows.map((row) => row.textContent)).toEqual(["GroupCount", "Acme4", "Birch2"]);
});

it("does not repeat a single count as the number of invoices behind it", async () => {
  const region = await askFor({
    kind: "count",
    rows: [{ label: null, currency: null, value: "7", invoices: 7 }],
  });
  expect(region).not.toHaveTextContent("from 7 invoices");
});

it("shows amounts by currency in a browser without Map.groupBy", async () => {
  const groupBy = Map.groupBy;
  Reflect.deleteProperty(Map, "groupBy");
  try {
    const region = await askFor({});
    expect(within(region).getByText("GBP 1,440.50")).toBeInTheDocument();
  } finally {
    Map.groupBy = groupBy;
  }
});

it("does not send a question that is too short once spaces are removed", async () => {
  const requests = stubApi(() => ({ body: makeAnswer() }));
  renderPage(<AskView />);
  await userEvent.type(input(), "  a  {Enter}");
  expect(requests).toEqual([]);
});

it("does not speak of a figure when a list was asked for", async () => {
  const region = await askFor({
    kind: "list",
    rows: [],
    invoices: [],
    total_invoices: 0,
    without_amount: 2,
  });
  expect(region).not.toHaveTextContent("figure");
  expect(region).toHaveTextContent("No invoice can be listed.");
});
