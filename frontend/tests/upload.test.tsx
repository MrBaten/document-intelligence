import { fireEvent, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { UploadPanel } from "@/components/documents/upload-panel";
import { MAX_FILE_BYTES, batchFiles, splitOversized } from "@/lib/upload";
import { makeDocument, renderPage } from "./helpers";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));

function file(name: string, size = 10): File {
  const result = new File(["x"], name);
  Object.defineProperty(result, "size", { value: size });
  return result;
}

type Reply = { status: number; body: unknown };

/** Answers each upload with the next reply and records the names that were sent. */
function stubUploads(replies: Reply[]): string[][] {
  const sent: string[][] = [];
  class FakeRequest {
    upload: { onprogress?: (event: unknown) => void } = {};
    status = 0;
    responseText = "";
    onload = () => {};
    open() {}
    abort() {}
    send(form: FormData) {
      sent.push(form.getAll("files").map((entry) => (entry as File).name));
      const reply = replies.shift()!;
      queueMicrotask(() => {
        this.status = reply.status;
        this.responseText = JSON.stringify(reply.body);
        this.onload();
      });
    }
  }
  vi.stubGlobal("XMLHttpRequest", FakeRequest);
  return sent;
}

function drop(files: File[]) {
  const target = screen.getByRole("region", { name: "Upload" });
  fireEvent.drop(target, { dataTransfer: { types: ["Files"], files } });
}

it("lists the reason for each refused file beside the accepted count", async () => {
  stubUploads([
    {
      status: 202,
      body: {
        accepted: [makeDocument()],
        rejected: [
          { filename: "notes.docx", code: "unsupported_file_type", message: "Not supported." },
          { filename: "<b>x</b>.pdf", code: "empty_file", message: "The file is empty." },
        ],
      },
    },
  ]);
  renderPage(<UploadPanel>{null}</UploadPanel>);
  drop([file("april.pdf"), file("notes.docx"), file("<b>x</b>.pdf")]);
  expect(await screen.findByText("1 file uploaded.")).toBeInTheDocument();
  expect(screen.getByText("2 files not accepted")).toBeInTheDocument();
  expect(screen.getByText("notes.docx").closest("li")).toHaveTextContent("Not supported.");
  expect(screen.getByText("<b>x</b>.pdf").closest("li")).toHaveTextContent("The file is empty.");
});

it("refuses an oversized file without sending it", async () => {
  const sent = stubUploads([{ status: 202, body: { accepted: [makeDocument()], rejected: [] } }]);
  renderPage(<UploadPanel>{null}</UploadPanel>);
  drop([file("huge.pdf", MAX_FILE_BYTES + 1), file("ok.pdf")]);
  expect(await screen.findByText("1 file uploaded.")).toBeInTheDocument();
  expect(screen.getByText("huge.pdf").closest("li")).toHaveTextContent("larger than 200 MB");
  expect(sent).toEqual([["ok.pdf"]]);
});

it("offers to send files again after a failed request", async () => {
  const sent = stubUploads([
    { status: 429, body: { detail: "Too many requests. Try again shortly." } },
    { status: 202, body: { accepted: [makeDocument()], rejected: [] } },
  ]);
  renderPage(<UploadPanel>{null}</UploadPanel>);
  drop([file("april.pdf")]);
  const failure = await screen.findByText("april.pdf");
  expect(failure.closest("li")).toHaveTextContent("Too many requests");
  await waitFor(() => expect(screen.getByRole("button", { name: "Upload again" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Upload again" }));
  expect(await screen.findByText("1 file uploaded.")).toBeInTheDocument();
  expect(sent).toEqual([["april.pdf"], ["april.pdf"]]);
});

it("sends a 200 MB file in one request and stays under the 256 MB request limit", () => {
  const largest = () => file("large.pdf", MAX_FILE_BYTES);
  const batches = batchFiles([file("a.pdf", 60 * 1024 * 1024), largest(), largest()]);
  expect(splitOversized([largest()]).rejected).toEqual([]);
  for (const batch of batches) {
    const bytes = batch.reduce((sum, entry) => sum + entry.size, 0);
    expect(bytes).toBeLessThan(256 * 1024 * 1024);
  }
});

it("groups files within the request limits and keeps their order", () => {
  const small = Array.from({ length: 60 }, (_, index) => file(`${index}.pdf`));
  const large = file("large.pdf", 150 * 1024 * 1024);
  const batches = batchFiles([...small, large, file("last.pdf")]);
  expect(batches.map((batch) => batch.length)).toEqual([50, 10, 1, 1]);
  expect(batches.flat().map((entry) => entry.name)).toEqual([
    ...small.map((entry) => entry.name),
    "large.pdf",
    "last.pdf",
  ]);
});
