import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { InvoiceReview } from "@/components/review/invoice-review";
import type { InvoiceDetail } from "@/lib/types";
import { makeDocument, makeInvoice, renderPage, stubApi } from "./helpers";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => {
  router.push.mockClear();
  router.replace.mockClear();
  Element.prototype.scrollIntoView = vi.fn();
  window.history.replaceState(null, "", "/invoices/inv-1");
});

function serve(state: { invoice: InvoiceDetail; signedOut?: boolean }) {
  return stubApi(({ method, url, body }) => {
    if (state.signedOut) return { status: 401, body: { detail: "Sign in." } };
    if (url.pathname.endsWith("/documents/doc-1")) return { body: makeDocument() };
    if (url.pathname.endsWith("/invoices")) {
      return { body: { items: [state.invoice, { id: "inv-2" }], total: 2, limit: 100, offset: 0 } };
    }
    if (method === "PATCH") {
      const { version, ...changes } = body as { version: number };
      if (version !== state.invoice.version) return { status: 409, body: { detail: "Stale." } };
      state.invoice = { ...state.invoice, ...changes, version: version + 1, needs_review: false };
    }
    return { body: state.invoice };
  });
}

const patches = (requests: { method: string; body: unknown }[]) =>
  requests.filter((request) => request.method === "PATCH").map((request) => request.body);

async function replace(label: string, value: string) {
  const input = await screen.findByLabelText(label);
  await userEvent.clear(input);
  await userEvent.type(input, value);
}

it("saves only the changed field and shows the saved state", async () => {
  const requests = serve({ invoice: makeInvoice() });
  renderPage(<InvoiceReview id="inv-1" />);
  await replace("Total", "1,450");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Saved")).toBeInTheDocument();
  expect(patches(requests)).toEqual([{ version: 3, total: "1450" }]);
  expect(screen.getByLabelText("Total")).toHaveValue("1,450.00");
});

it("keeps edits through a conflict and saves them on the latest version", async () => {
  const state = { invoice: makeInvoice() };
  const requests = serve(state);
  renderPage(<InvoiceReview id="inv-1" />);
  await replace("Total", "1450");
  state.invoice = makeInvoice({ version: 7, total: "1500", customer_name: "Northgate Group" });

  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await userEvent.click(await screen.findByRole("button", { name: "Load latest version" }));

  expect(await screen.findByText(/the other person saved/)).toHaveTextContent("1,500.00");
  expect(screen.getByLabelText("Total")).toHaveValue("1,450.00");
  expect(screen.getByLabelText("Customer")).toHaveValue("Northgate Group");

  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByText("Saved");
  expect(patches(requests).at(-1)).toEqual({ version: 7, total: "1450" });
});

it("can take the other person's value after a conflict", async () => {
  const state = { invoice: makeInvoice() };
  serve(state);
  renderPage(<InvoiceReview id="inv-1" />);
  await replace("Total", "1450");
  state.invoice = makeInvoice({ version: 4, total: "1500" });
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await userEvent.click(await screen.findByRole("button", { name: "Load latest version" }));
  await userEvent.click(await screen.findByRole("button", { name: "Use theirs" }));
  expect(screen.getByLabelText("Total")).toHaveValue("1,500.00");
  expect(screen.getByText("No changes")).toBeInTheDocument();
});

it("goes to login when the session ends and restores the edits afterwards", async () => {
  const state = { invoice: makeInvoice(), signedOut: false };
  serve(state);
  const first = renderPage(<InvoiceReview id="inv-1" />);
  await replace("Supplier", "Hartwell Ltd");
  state.signedOut = true;
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(router.replace).toHaveBeenCalledWith("/login?next=%2Finvoices%2Finv-1"),
  );

  first.unmount();
  state.signedOut = false;
  renderPage(<InvoiceReview id="inv-1" />);
  expect(await screen.findByLabelText("Supplier")).toHaveValue("Hartwell Ltd");
  expect(screen.getByText("Your unsaved changes were restored.")).toBeInTheDocument();
});

it("does not save an amount it cannot read", async () => {
  const requests = serve({ invoice: makeInvoice() });
  renderPage(<InvoiceReview id="inv-1" />);
  await replace("Total", "1.450,00");
  expect(screen.getByLabelText("Total")).toBeInvalid();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Total"), "{Enter}");
  expect(patches(requests)).toEqual([]);
});

it("shows the page a field was read from", async () => {
  serve({ invoice: makeInvoice() });
  renderPage(<InvoiceReview id="inv-1" />);
  expect(await screen.findByAltText("Page 1 of the document")).toBeInTheDocument();
  await userEvent.click(screen.getByLabelText("Total"));
  expect(screen.getByAltText("Page 2 of the document")).toBeInTheDocument();
});

it("shows expected against actual and opens the field of an issue", async () => {
  const issue = {
    code: "total_mismatch",
    severity: "error" as const,
    field: "total",
    message: "The parts do not equal the total.",
    expected: "1440.5",
    actual: "1450",
  };
  serve({ invoice: makeInvoice({ issues: [issue] }) });
  renderPage(<InvoiceReview id="inv-1" />);
  const row = (await screen.findByText(issue.message)).closest("li")!;
  expect(within(row).getByText("1,440.50")).toBeInTheDocument();
  expect(within(row).getByText("1,450.00")).toBeInTheDocument();
  await userEvent.click(within(row).getByRole("button", { name: "Total" }));
  expect(screen.getByLabelText("Total")).toHaveFocus();
});

it("asks before a link drops unsaved edits", async () => {
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  serve({ invoice: makeInvoice() });
  renderPage(<InvoiceReview id="inv-1" />);
  await userEvent.click(await screen.findByRole("link", { name: "april.pdf" }));
  expect(confirm).not.toHaveBeenCalled();
  await replace("Supplier", "Hartwell Ltd");
  await userEvent.click(screen.getByRole("link", { name: "april.pdf" }));
  expect(confirm).toHaveBeenCalledOnce();
  expect(screen.getByLabelText("Supplier")).toHaveValue("Hartwell Ltd");
});

it("opens the next invoice after saving", async () => {
  serve({ invoice: makeInvoice() });
  renderPage(<InvoiceReview id="inv-1" />);
  await replace("Total", "1450");
  await userEvent.click(await screen.findByRole("button", { name: "Save and next" }));
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/invoices/inv-2"));
});
