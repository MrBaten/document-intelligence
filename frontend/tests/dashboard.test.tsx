import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { DashboardView } from "@/components/dashboard/dashboard-view";
import type { Dashboard } from "@/lib/types";
import { renderPage, stubApi } from "./helpers";

const navigation = vi.hoisted(() => ({ search: "", push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: navigation.push }),
  usePathname: () => "/dashboard",
  useSearchParams: () => new URLSearchParams(navigation.search),
}));

beforeEach(() => {
  navigation.search = "";
  navigation.push.mockClear();
});

function makeDashboard(changes: Partial<Dashboard> = {}): Dashboard {
  return {
    documents: {
      queued: 0,
      processing: 0,
      completed: 3,
      needs_review: 1,
      failed: 1,
    },
    invoices: 6,
    needs_review: 0,
    copies: 0,
    without_amount: 0,
    ai_cost_usd: "0.0042",
    currencies: [
      {
        currency: "GBP",
        total: "1234567.8",
        invoices: 4,
        suppliers: [
          { label: "Hartwell & Sons", total: "1234667.8", invoices: 2 },
          { label: "Credit Co", total: "-100", invoices: 1 },
        ],
        months: [{ label: "2026-03", total: "1234567.8", invoices: 4 }],
      },
      {
        currency: "EUR",
        total: "99.5",
        invoices: 1,
        suppliers: [{ label: "Berlin GmbH", total: "99.5", invoices: 1 }],
        months: [],
      },
    ],
    issues: [{ code: "total_mismatch", severity: "error", invoices: 2 }],
    ...changes,
  };
}

async function show(changes: Partial<Dashboard> = {}) {
  stubApi(() => ({ body: makeDashboard(changes) }));
  renderPage(<DashboardView />);
  await screen.findByText("Documents");
}

const row = (name: string) => screen.getByText(name).closest("tr")!;

it("shows one currency with exact amounts and puts the choice in the URL", async () => {
  await show();
  expect(screen.getByText("GBP 1,234,567.80")).toBeInTheDocument();
  expect(row("Mar 2026")).toHaveTextContent("1,234,567.80");
  expect(screen.queryByText("Berlin GmbH")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Hartwell & Sons" })).toHaveAttribute(
    "href",
    "/invoices?supplier=Hartwell+%26+Sons&currency=GBP",
  );
  expect(screen.getByText("USD 0.0042")).toBeInTheDocument();
  expect(screen.getByText(/Shows 3 of 4 invoices/)).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Currency"), "EUR");
  expect(navigation.push).toHaveBeenCalledWith("/dashboard?currency=EUR", {
    scroll: false,
  });
});

it.each([
  ["currency=EUR", "EUR 99.50"],
  ["currency=XXX", "GBP 1,234,567.80"],
])("reads %s from the URL", async (search, total) => {
  navigation.search = search;
  await show();
  expect(screen.getByText(total)).toBeInTheDocument();
});

it("draws no bar for a negative total", async () => {
  await show();
  expect(within(row("Credit Co")).queryByTestId("bar")).not.toBeInTheDocument();
  expect(row("Credit Co")).toHaveTextContent("-100.00");
  expect(within(row("Hartwell & Sons")).getByTestId("bar")).toHaveStyle({
    width: "100%",
  });
});

it("has no notes when none apply", async () => {
  await show();
  expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
});

it.each([
  [
    1,
    "1 stored invoice repeats another one",
    "1 invoice has no total or currency and is",
  ],
  [
    2,
    "2 stored invoices repeat others",
    "2 invoices have no total or currency and are",
  ],
])("words the notes for %i", async (count, copies, without) => {
  await show({ copies: count, without_amount: count, needs_review: count });
  const [review, first, second] = screen.getAllByRole("listitem");
  expect(review).toHaveTextContent("still need review");
  expect(first).toHaveTextContent(copies);
  expect(second).toHaveTextContent(without);
});

it("links to the documents page when there are no documents", async () => {
  stubApi(() => ({
    body: makeDashboard({
      documents: {
        queued: 0,
        processing: 0,
        completed: 0,
        needs_review: 0,
        failed: 0,
      },
      currencies: [],
    }),
  }));
  renderPage(<DashboardView />);
  expect(
    await screen.findByRole("link", { name: "Upload documents" }),
  ).toHaveAttribute("href", "/documents");
});

it("shows the error and lets the reader try again", async () => {
  let fail = true;
  stubApi(() =>
    fail
      ? { status: 400, body: { detail: "Broken." } }
      : { body: makeDashboard() },
  );
  renderPage(<DashboardView />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Broken.");
  fail = false;
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("GBP 1,234,567.80")).toBeInTheDocument();
});

it.each([
  ["0.004213", "USD 0.0042"],
  ["1.999999", "USD 2.00"],
  ["0.000012", "under USD 0.0001"],
  ["0", "USD 0.00"],
])("shows an AI cost of %s as %s", async (cost, shown) => {
  await show({ ai_cost_usd: cost });
  expect(screen.getByText(shown)).toBeInTheDocument();
});

const busy = {
  queued: 1,
  processing: 1,
  completed: 0,
  needs_review: 0,
  failed: 0,
};
const settled = { ...busy, queued: 0, processing: 0, completed: 2 };

it("refreshes while documents are processing, then stops", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let documents = busy;
  const requests = stubApi(() => ({ body: makeDashboard({ documents }) }));
  renderPage(<DashboardView />);
  expect(
    await screen.findByText(/2 documents are still being processed/),
  ).toBeInTheDocument();
  documents = settled;
  await act(() => vi.advanceTimersByTimeAsync(2500));
  expect(screen.queryByText(/still being processed/)).not.toBeInTheDocument();
  const asked = requests.length;
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(requests).toHaveLength(asked);
  vi.useRealTimers();
});

it("does not claim that an unchecked invoice is in the amounts", async () => {
  // The only invoice to review has no total, so it is in no amount.
  await show({ needs_review: 1, without_amount: 1 });
  expect(
    screen.queryByText(/Amounts include invoices/),
  ).not.toBeInTheDocument();
  expect(
    screen.getByText(/Amounts may include invoices that still need review/),
  ).toBeVisible();
});
