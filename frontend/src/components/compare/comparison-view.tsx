"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { LoadError, Loading, PageHeading, buttonClass } from "@/components/ui";
import { formatTimestamp } from "@/lib/dates";
import { reconciliation } from "@/lib/queries";
import type { Reconciliation, ReconciliationResult } from "@/lib/types";
import { useUrlState } from "@/lib/use-url-state";
import { ComparisonResults } from "./comparison-results";

export function ComparisonView({ id }: { id: string }) {
  const { data, error, isPending, refetch } = useQuery(reconciliation(id));
  if (isPending) return <Loading what="comparison" />;
  if (!data) return <LoadError error={error!} retry={() => void refetch()} />;
  return <Comparison comparison={data} />;
}

function Comparison({ comparison }: { comparison: Reconciliation }) {
  const { params, update, offset } = useUrlState();
  return (
    <>
      <PageHeading title="Comparison">
        <Link className={buttonClass()} href="/compare">
          New comparison
        </Link>
      </PageHeading>
      <dl className="mb-4 grid gap-x-8 gap-y-2 border border-line bg-surface px-3 py-2 sm:grid-cols-[auto_auto_1fr]">
        {(["left", "right"] as const).map((side) => {
          const document = comparison[`${side}_document`];
          return (
            <div key={side} className="min-w-0">
              <dt className="text-xs text-muted">{side === "left" ? "Left" : "Right"}</dt>
              <dd className="wrap-anywhere">
                <Link className="link font-medium" href={`/documents/${document.id}`}>
                  {document.filename}
                </Link>
              </dd>
            </div>
          );
        })}
        <div>
          <dt className="text-xs text-muted">Values as of</dt>
          <dd className="tabular-nums">{formatTimestamp(comparison.created_at)}</dd>
        </div>
      </dl>
      <ComparisonResults
        items={comparison.items}
        counts={comparison.counts}
        result={params.get("result") as ReconciliationResult | null}
        offset={offset}
        onResult={(result) => update({ result, offset: null })}
        onOffset={(next) => update({ offset: next || null })}
      />
    </>
  );
}
