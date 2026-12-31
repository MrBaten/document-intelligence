import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Providers } from "@/components/providers";
import { InvoiceReview } from "@/components/review/invoice-review";
import type { InvoicePatch } from "@/lib/draft";
import type { InvoiceDetail } from "@/lib/types";
import { makeDocument, makeInvoice, renderPage, stubApi } from "./helpers";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(),
}));

const API = "/api/v1";
const NEXT_IMAGE = `${API}/documents/doc-2/pages/4/image`;

let images: string[];

beforeEach(() => {
  images = [];
  router.push.mockClear();
  router.replace.mockClear();
  vi.stubGlobal(
    "Image",
    class {
      set src(url: string) {
        images.push(url);
      }
    },
  );
});

afterEach(() => {
  Reflect.deleteProperty(navigator, "connection");
});

/** Two invoices in two documents. The first is followed by `next`, the second by none. */
function serve({ next = "inv-2" as string | null, fileType = "pdf", broken = false } = {}) {
  const invoices: Record<string, InvoiceDetail> = {
    "inv-1": makeInvoice(),
    "inv-2": makeInvoice({
      id: "inv-2",
      document_id: "doc-2",
      page_start: 4,
      page_end: 4,
      invoice_number: "B-200",
    }),
  };
  const requests = stubApi(({ method, url, body }) => {
    const [kind, id = "", part, page] = url.pathname.slice(API.length + 1).split("/");
    if (kind === "documents" && part === "pages") {
      const text = `Text of ${id}, page ${page}`;
      return {
        body: { page_number: Number(page), sheet_name: null, method: "spreadsheet", text },
      };
    }
    if (kind === "documents") return { body: makeDocument({ id, file_type: fileType }) };
    if (part === "neighbours") {
      const following = id === "inv-1" ? next : null;
      return { body: { previous: null, next: following, position: 1, total: 2 } };
    }
    const invoice = invoices[id];
    if (!invoice || (broken && id === "inv-2")) {
      return { status: 404, body: { detail: "Not found." } };
    }
    if (method === "PATCH") {
      const { version, ...changes } = body as InvoicePatch;
      if (version !== invoice.version) return { status: 409, body: { detail: "Stale." } };
      invoices[id] = { ...invoice, ...changes, version: version + 1 } as InvoiceDetail;
    }
    return { body: invoices[id] };
  });
  const asked = (path: string) =>
    requests.filter((request) => request.method === "GET" && request.path === API + path).length;
  return { invoices, requests, asked };
}

const idle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

/** Opens the first invoice and waits until the next one is known. */
async function openFirst() {
  const view = renderPage(<InvoiceReview key="inv-1" id="inv-1" />);
  await screen.findByRole("navigation", { name: "Invoices needing review" });
  await idle();
  return view;
}

const currentImage = () => screen.getByAltText("Page 1 of the document");

function openSecond(view: Awaited<ReturnType<typeof openFirst>>) {
  view.rerender(
    <Providers>
      <InvoiceReview key="inv-2" id="inv-2" />
    </Providers>,
  );
}

it.each(["load", "error"] as const)(
  "loads the next invoice, its document and its page after the %s of the current image",
  async (event) => {
    const { asked } = serve();
    await openFirst();
    expect(asked("/invoices/inv-2")).toBe(0);
    expect(asked("/documents/doc-2")).toBe(0);
    expect(images).toEqual([]);

    fireEvent[event](currentImage());
    await waitFor(() => expect(images).toEqual([NEXT_IMAGE]));
    expect(asked("/invoices/inv-2")).toBe(1);
    expect(asked("/documents/doc-2")).toBe(1);
  },
);

it("loads one invoice ahead and leaves its neighbours for when it is opened", async () => {
  const { asked } = serve();
  await openFirst();
  fireEvent.load(currentImage());
  fireEvent.load(currentImage());
  await waitFor(() => expect(images).toHaveLength(1));
  await idle();
  expect(images).toHaveLength(1);
  expect(asked("/invoices/inv-2")).toBe(1);
  expect(asked("/invoices/inv-2/neighbours")).toBe(0);
});

it("loads the text of the next page when the document is a spreadsheet", async () => {
  const { asked } = serve({ fileType: "xlsx" });
  await openFirst();
  await waitFor(() => expect(asked("/documents/doc-2/pages/4")).toBe(1));
  await idle();
  expect(images).toEqual([]);
});

it.each([
  ["at the end of the list", null],
  ["when the next invoice is this one", "inv-1"],
])("loads nothing ahead %s", async (_, next) => {
  const { requests } = serve({ next });
  await openFirst();
  const before = requests.length;
  fireEvent.load(currentImage());
  await idle();
  expect(requests).toHaveLength(before);
  expect(images).toEqual([]);
});

it("loads nothing ahead when the browser asks to save data", async () => {
  Object.defineProperty(navigator, "connection", {
    configurable: true,
    value: { saveData: true },
  });
  const { asked } = serve();
  await openFirst();
  fireEvent.load(currentImage());
  await idle();
  expect(asked("/invoices/inv-2")).toBe(0);
  expect(images).toEqual([]);
});

it("does not show that loading ahead failed", async () => {
  const { asked } = serve({ broken: true });
  await openFirst();
  fireEvent.load(currentImage());
  await waitFor(() => expect(asked("/invoices/inv-2")).toBe(1));
  await idle();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("A-100");
  expect(screen.queryByText(/not found/i)).not.toBeInTheDocument();
  expect(router.replace).not.toHaveBeenCalled();
  expect(images).toEqual([]);
});

it("opens the next invoice at once and then shows its newest version", async () => {
  const { invoices, asked } = serve();
  const view = await openFirst();
  fireEvent.load(currentImage());
  await waitFor(() => expect(images).toHaveLength(1));
  invoices["inv-2"] = makeInvoice({ ...invoices["inv-2"], version: 7, total: "1500" });

  openSecond(view);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("B-200");
  expect(screen.getByAltText("Page 4 of the document")).toHaveAttribute("src", NEXT_IMAGE);
  await waitFor(() => expect(screen.getByLabelText("Total")).toHaveValue("1,500.00"));
  expect(screen.getByText("No changes")).toBeInTheDocument();
  expect(asked("/invoices/inv-2")).toBe(2);
});

it("still finds a conflict when the invoice was changed after it was loaded ahead", async () => {
  const { invoices, requests } = serve();
  const view = await openFirst();
  fireEvent.load(currentImage());
  await waitFor(() => expect(images).toHaveLength(1));
  const theirs = makeInvoice({
    ...invoices["inv-2"],
    version: 7,
    customer_name: "Northgate Group",
  });
  invoices["inv-2"] = theirs;

  // Hold back the newer version, so that the edit is made on the copy loaded ahead.
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  const answer = window.fetch;
  vi.stubGlobal("fetch", async (input: string, init: RequestInit = {}) => {
    if (input === `${API}/invoices/inv-2` && !init.method) await held;
    return answer(input, init);
  });
  openSecond(view);
  await userEvent.clear(screen.getByLabelText("Total"));
  await userEvent.type(screen.getByLabelText("Total"), "1450");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  const latest = await screen.findByRole("button", { name: "Load latest version" });
  expect(invoices["inv-2"]).toBe(theirs);

  release();
  await userEvent.click(latest);
  await waitFor(() => expect(screen.getByLabelText("Customer")).toHaveValue("Northgate Group"));
  expect(screen.getByLabelText("Total")).toHaveValue("1,450.00");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByText(/^Saved/);
  expect(requests.filter(({ method }) => method === "PATCH").map(({ body }) => body)).toEqual([
    { version: 3, total: "1450" },
    { version: 7, total: "1450" },
  ]);
});
