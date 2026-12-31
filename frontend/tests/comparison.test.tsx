import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { ComparisonResults } from "@/components/compare/comparison-results";
import type { ReconciliationItem } from "@/lib/types";
import { makeInvoice } from "./helpers";

const items: ReconciliationItem[] = [
  {
    result: "matched",
    matched_by: "invoice_number",
    left: makeInvoice({ id: "l1", invoice_number: "M-1" }),
    right: makeInvoice({ id: "r1", invoice_number: "M-1" }),
    left_available: true,
    right_available: true,
    not_compared: [],
    differences: {},
  },
  {
    result: "missing_right",
    matched_by: null,
    left: makeInvoice({ id: "l2", invoice_number: "R-1", total: "75" }),
    right: null,
    left_available: true,
    right_available: true,
    not_compared: [],
    differences: {},
  },
  {
    result: "mismatched",
    matched_by: "invoice_number",
    left: makeInvoice({ id: "l3", invoice_number: "X-1", total: "10" }),
    right: makeInvoice({ id: "r3", invoice_number: "X-1", total: "1012.5" }),
    left_available: true,
    right_available: true,
    not_compared: [],
    differences: {
      total: { left: "10", right: "1012.5" },
      invoice_date: { left: "2026-04-03", right: null },
    },
  },
];
const counts = { matched: 1, mismatched: 1, missing_right: 1 };

function show(
  result: ReconciliationItem["result"] | null,
  onResult = vi.fn(),
  shown: ReconciliationItem[] = items,
) {
  render(
    <ComparisonResults
      items={shown}
      counts={counts}
      result={result}
      offset={0}
      onResult={onResult}
      onOffset={vi.fn()}
    />,
  );
  return onResult;
}

const groups = () => screen.getAllByRole("rowgroup").slice(1);

it("lists rows that need attention first", () => {
  show(null);
  expect(groups().map((group) => within(group).getAllByRole("link")[0]!.textContent)).toEqual([
    "X-1",
    "R-1",
    "M-1",
  ]);
});

it("shows each differing field side by side with the difference", () => {
  show("mismatched");
  const group = groups()[0]!;
  const total = within(group).getByRole("cell", { name: "Total" }).closest("tr")!;
  expect(total).toHaveTextContent("GBP 10.00GBP 1,012.50+1,002.50");
  const date = within(group).getByRole("cell", { name: "Invoice date" }).closest("tr")!;
  expect(date).toHaveTextContent("3 Apr 2026Empty");
});

it("says which side an invoice is missing from", () => {
  show("missing_right");
  const total = screen.getByRole("cell", { name: "Total" }).closest("tr")!;
  const [, left, right] = within(total).getAllByRole("cell");
  expect(left).toHaveTextContent("75.00");
  expect(right).toHaveTextContent("Not found");
});

it("shows a zero count for a result the API leaves out, and an empty list for it", async () => {
  const onResult = show("missing_left");
  expect(screen.getByRole("button", { name: "0 Missing in left" })).toBePressed();
  expect(screen.getByText("No invoices have this result.")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "1 Matched" }));
  expect(onResult).toHaveBeenCalledWith("matched");
});

it("links only to invoices that still exist and keeps their values", () => {
  show(null, vi.fn(), [{ ...items[2]!, left_available: false }]);
  const targets = screen.getAllByRole("link").map((link) => link.getAttribute("href"));
  expect(new Set(targets)).toEqual(new Set(["/invoices/r3"]));
  expect(screen.getByText("10.00")).toBeInTheDocument();
});

it("shows no link when neither invoice exists any more", () => {
  show(null, vi.fn(), [{ ...items[0]!, left_available: false, right_available: false }]);
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(screen.getAllByText("M-1")[0]).toBeInTheDocument();
});

it("names the fields that a match does not cover", () => {
  show("matched", vi.fn(), [{ ...items[0]!, not_compared: ["tax", "invoice_date"] }]);
  expect(screen.getAllByText("Not compared: tax, invoice date")[0]).toBeInTheDocument();
});
