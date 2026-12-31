import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { ApiError } from "@/lib/api";
import { documentList, pollInterval, reviewNeighbours, shouldRetry } from "@/lib/queries";
import type { DocumentStatus } from "@/lib/types";
import { makeDocument, stubApi } from "./helpers";

afterEach(() => {
  vi.useRealTimers();
});

function List() {
  const documents = useQuery(documentList({}));
  return <p>{documents.data?.items[0]?.status}</p>;
}

it("polls while a document is active and stops once it settles", async () => {
  vi.useFakeTimers();
  const statuses: DocumentStatus[] = ["queued", "processing", "completed"];
  const requests = stubApi(() => ({
    body: {
      items: [makeDocument({ status: statuses.shift() ?? "completed" })],
      total: 1,
      limit: 50,
      offset: 0,
    },
  }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <List />
    </QueryClientProvider>,
  );
  await act(() => vi.advanceTimersByTimeAsync(4500));
  expect(screen.getByText("completed")).toBeInTheDocument();
  expect(requests).toHaveLength(3);
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(requests).toHaveLength(3);
});

it("does not poll for settled or missing documents", () => {
  const settled = (["completed", "needs_review", "failed"] as const).map((status) =>
    makeDocument({ status }),
  );
  expect(pollInterval(settled)).toBe(false);
  expect(pollInterval(undefined)).toBe(false);
  expect(pollInterval([...settled, makeDocument({ status: "queued" })])).toBe(2000);
});

it("retries server errors but not refusals", () => {
  expect(shouldRetry(0, new ApiError(503, ""))).toBe(true);
  expect(shouldRetry(0, new ApiError(404, ""))).toBe(false);
  expect(shouldRetry(2, new ApiError(503, ""))).toBe(false);
});

it("finds the invoices before and after one with a single request", async () => {
  const answer = { previous: "inv-98", next: "inv-100", position: 100, total: 150 };
  const requests = stubApi(() => ({ body: answer }));
  expect(await new QueryClient().fetchQuery(reviewNeighbours("inv-99"))).toEqual(answer);
  expect(requests.map((request) => request.path)).toEqual(["/api/v1/invoices/inv-99/neighbours"]);
});
