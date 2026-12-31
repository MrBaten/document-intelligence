import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { ReprocessDialog } from "@/components/documents/document-actions";
import { DocumentsView } from "@/components/documents/documents-view";
import type { DocumentRecord } from "@/lib/types";
import { makeDocument, renderPage, stubApi } from "./helpers";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/documents",
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => {
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) {
    this.open = true;
  };
});

function serve(document: DocumentRecord, status = 202) {
  const requests = stubApi(({ method }) =>
    method === "POST"
      ? { status, body: status === 202 ? document : { detail: "Nothing to retry." } }
      : { body: { items: [document], total: 1, limit: 50, offset: 0 } },
  );
  return () => requests.filter((request) => request.method === "POST").map(({ path }) => path);
}

const url = (fromStart: boolean) => `/api/v1/documents/doc-1/reprocess?from_start=${fromStart}`;
const confirm = () => userEvent.click(screen.getByRole("button", { name: "Reprocess" }));

it("offers no choice for a finished document and says that everything is deleted", async () => {
  const document = makeDocument();
  const posts = serve(document);
  renderPage(<ReprocessDialog document={document} onClose={vi.fn()} />);
  expect(screen.queryByRole("radio")).not.toBeInTheDocument();
  expect(screen.getByText(/All invoices .* corrections are deleted/)).toBeInTheDocument();
  await confirm();
  await waitFor(() => expect(posts()).toEqual([url(true)]));
});

it.each([
  ["failed", 0, "Continue from where it stopped"],
  ["needs_review", 2, "Extract only the failed invoices again"],
] as const)("keeps finished work by default when %s with %i failed", async (status, failed, name) => {
  const document = makeDocument({ status, failed_invoices: failed });
  const posts = serve(document);
  renderPage(<ReprocessDialog document={document} onClose={vi.fn()} />);
  expect(screen.getByRole("radio", { name: new RegExp(`^${name}`) })).toBeChecked();
  await confirm();
  await waitFor(() => expect(posts()).toEqual([url(false)]));
});

it("starts over only when that is chosen", async () => {
  const document = makeDocument({ status: "failed" });
  const posts = serve(document);
  renderPage(<ReprocessDialog document={document} onClose={vi.fn()} />);
  await userEvent.click(screen.getByRole("radio", { name: /^Start over/ }));
  await confirm();
  await waitFor(() => expect(posts()).toEqual([url(true)]));
});

it("stays open and shows why the API refused", async () => {
  const document = makeDocument({ failed_invoices: 1 });
  serve(document, 409);
  const onClose = vi.fn();
  renderPage(<ReprocessDialog document={document} onClose={onClose} />);
  await confirm();
  expect(await screen.findByText("Nothing to retry.")).toBeInTheDocument();
  expect(onClose).not.toHaveBeenCalled();
});

it("retries a failed document from the list at once", async () => {
  const posts = serve(makeDocument({ status: "failed" }));
  renderPage(<DocumentsView />);
  await userEvent.click(await screen.findByRole("button", { name: "Retry april.pdf" }));
  await waitFor(() => expect(posts()).toEqual([url(false)]));
});

it("asks what to do before retrying failed invoices from the list", async () => {
  const posts = serve(makeDocument({ status: "needs_review", failed_invoices: 2 }));
  renderPage(<DocumentsView />);
  await userEvent.click(await screen.findByRole("button", { name: "Retry april.pdf" }));
  expect(screen.getByText(/The 2 invoices that failed are extracted again/)).toBeInTheDocument();
  expect(posts()).toEqual([]);
});

it("offers no retry when nothing failed", async () => {
  serve(makeDocument({ status: "needs_review" }));
  renderPage(<DocumentsView />);
  await screen.findByRole("button", { name: "Delete april.pdf" });
  expect(screen.queryByRole("button", { name: /^Retry/ })).not.toBeInTheDocument();
});
