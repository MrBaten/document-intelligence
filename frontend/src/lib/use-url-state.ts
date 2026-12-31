"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";
import { queryString } from "./api";

type Changes = Record<string, string | number | null | undefined>;

/** Reads page state from the query string and writes changes back to it. */
export function useUrlState() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const update = useCallback(
    (changes: Changes) => {
      const next = { ...Object.fromEntries(params), ...changes };
      router.push(pathname + queryString(next), { scroll: false });
    },
    [params, pathname, router],
  );

  const offset = Number(params.get("offset"));
  return { params, update, offset: Number.isInteger(offset) && offset > 0 ? offset : 0 };
}
