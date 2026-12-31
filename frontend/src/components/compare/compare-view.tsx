"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  Button,
  Empty,
  LoadError,
  Loading,
  Notice,
  PageHeading,
  Panel,
  StatusTag,
} from "@/components/ui";
import { sendJson } from "@/lib/api";
import { formatTimestamp } from "@/lib/dates";
import { documentDetail, finishedDocuments } from "@/lib/queries";
import type { DocumentRecord, Reconciliation } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";

export function CompareView() {
  const router = useRouter();
  const { params, update } = useUrlState();
  const left = params.get("left");
  const right = params.get("right");
  const compare = useMutation({
    mutationFn: (body: { left_document_id: string; right_document_id: string }) =>
      sendJson<Reconciliation>("POST", "/reconciliations", body),
    onSuccess: ({ id }) => router.push(`/compare/${id}`),
  });

  return (
    <>
      <PageHeading title="Compare two documents">
        <Button
          kind="primary"
          disabled={!left || !right || compare.isPending}
          onClick={() => {
            if (left && right) {
              compare.mutate({ left_document_id: left, right_document_id: right });
            }
          }}
        >
          {compare.isPending ? "Comparing" : "Compare"}
        </Button>
      </PageHeading>
      {compare.isError && (
        <div className="mb-3">
          <Notice tone="bad">{compare.error.message}</Notice>
        </div>
      )}
      <div className="grid items-start gap-4 md:grid-cols-2">
        <Picker
          title="Left document"
          selected={left}
          excluded={right}
          onSelect={(id) => update({ left: id })}
        />
        <Picker
          title="Right document"
          selected={right}
          excluded={left}
          onSelect={(id) => update({ right: id })}
        />
      </div>
    </>
  );
}

function Picker({
  title,
  selected,
  excluded,
  onSelect,
}: {
  title: string;
  selected: string | null;
  excluded: string | null;
  onSelect: (id: string | null) => void;
}) {
  if (selected) return <Chosen title={title} id={selected} onClear={() => onSelect(null)} />;
  return <Choices title={title} excluded={excluded} onSelect={onSelect} />;
}

function Chosen({ title, id, onClear }: { title: string; id: string; onClear: () => void }) {
  const document = useQuery(documentDetail(id));
  return (
    <Panel
      title={title}
      aside={
        <button type="button" className="link" onClick={onClear}>
          Change
        </button>
      }
    >
      {document.isPending ? (
        <Loading what="document" />
      ) : document.isError ? (
        <LoadError error={document.error} retry={() => void document.refetch()} />
      ) : (
        <div className="flex items-start justify-between gap-3 p-3">
          <DocumentSummary document={document.data} />
          <StatusTag status={document.data.status} />
        </div>
      )}
    </Panel>
  );
}

function Choices({
  title,
  excluded,
  onSelect,
}: {
  title: string;
  excluded: string | null;
  onSelect: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const documents = useQuery(finishedDocuments(q));
  const choices = documents.data?.filter((document) => document.id !== excluded);

  return (
    <Panel title={title}>
      <form
        className="flex items-end gap-2 border-b border-line p-3"
        onSubmit={(event) => {
          event.preventDefault();
          setQ(String(new FormData(event.currentTarget).get("q")).trim());
        }}
      >
        <label className="min-w-0 flex-1">
          <span className="mb-1 block text-muted">File name</span>
          <input className="control w-full" type="search" name="q" maxLength={200} />
        </label>
        <Button type="submit">Find</Button>
      </form>
      {documents.isPending ? (
        <Loading what="documents" />
      ) : documents.isError && !documents.data ? (
        <LoadError error={documents.error} retry={() => void documents.refetch()} />
      ) : choices?.length === 0 ? (
        <Empty>
          {q ? `No finished document is named “${q}”.` : "No other finished documents to choose."}
        </Empty>
      ) : (
        <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto">
          {choices?.map((document) => (
            <li key={document.id}>
              <button
                type="button"
                className="flex w-full items-start justify-between gap-3 px-3 py-2 text-left -outline-offset-2 hover:bg-page"
                onClick={() => onSelect(document.id)}
              >
                <DocumentSummary document={document} />
                <StatusTag status={document.status} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function DocumentSummary({ document }: { document: DocumentRecord }) {
  const { filename, pages_total, created_at } = document;
  return (
    <span className="min-w-0">
      <span className="block font-medium wrap-anywhere">{filename}</span>
      <span className="block text-muted tabular-nums">
        {pages_total} {pages_total === 1 ? "page" : "pages"}, {formatTimestamp(created_at)}
      </span>
    </span>
  );
}
