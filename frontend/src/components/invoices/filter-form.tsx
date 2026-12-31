"use client";

import type { FormEvent, ReactNode } from "react";
import { Button } from "@/components/ui";
import { canonicalAmount } from "@/lib/amount";
import { FILTER_NAMES, type FilterName, type InvoiceFilters } from "@/lib/queries";

const INPUTS: { name: FilterName; label: string; type?: "date" | "amount"; size: string }[] = [
  { name: "supplier", label: "Supplier", size: "sm:w-40" },
  { name: "customer", label: "Customer", size: "sm:w-40" },
  { name: "invoice_number", label: "Invoice number", size: "sm:w-32" },
  { name: "currency", label: "Currency", size: "sm:w-20" },
  { name: "date_from", label: "Date from", type: "date", size: "sm:w-36" },
  { name: "date_to", label: "Date to", type: "date", size: "sm:w-36" },
  { name: "total_min", label: "Total from", type: "amount", size: "sm:w-28" },
  { name: "total_max", label: "Total to", type: "amount", size: "sm:w-28" },
];

export function readFilters(params: URLSearchParams): InvoiceFilters {
  const filters: InvoiceFilters = {};
  for (const name of FILTER_NAMES) {
    const value = params.get(name);
    if (value) filters[name] = value;
  }
  return filters;
}

export function noFilters(): Record<FilterName, null> {
  return Object.fromEntries(FILTER_NAMES.map((name) => [name, null])) as Record<FilterName, null>;
}

function normalize(input: HTMLInputElement): string {
  const text = input.value.trim();
  if (input.name === "currency") return text.toUpperCase();
  if (input.inputMode === "decimal" && text) return canonicalAmount(text) ?? text;
  return text;
}

export function FilterForm({
  filters,
  before,
  onApply,
}: {
  filters: InvoiceFilters;
  /** Inputs above the filters. They bring their own submit button. */
  before?: ReactNode;
  onApply: (values: Record<string, string>) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    for (const input of form.querySelectorAll<HTMLInputElement>('input[inputmode="decimal"]')) {
      const invalid = input.value.trim() !== "" && canonicalAmount(input.value) === null;
      input.setCustomValidity(invalid ? "Enter a number such as 1250.00" : "");
    }
    if (!form.reportValidity()) return;
    const values: Record<string, string> = {};
    for (const element of form.elements) {
      if (element instanceof HTMLInputElement && element.name) {
        values[element.name] = normalize(element);
      }
    }
    onApply(values);
  }

  return (
    <form
      key={JSON.stringify(filters)}
      onSubmit={submit}
      onInput={(event) => {
        if (event.target instanceof HTMLInputElement) event.target.setCustomValidity("");
      }}
    >
      {before}
      <div className="grid grid-cols-2 items-end gap-3 sm:flex sm:flex-wrap">
        {INPUTS.map(({ name, label, type, size }) => (
          <label key={name} className="min-w-0">
            <span className="mb-1 block text-muted">{label}</span>
            <input
              className={`control w-full ${size} ${type === "amount" ? "control-number" : ""}`}
              name={name}
              type={type === "date" ? "date" : "text"}
              inputMode={type === "amount" ? "decimal" : undefined}
              maxLength={name === "currency" ? 3 : name === "invoice_number" ? 128 : 200}
              pattern={name === "currency" ? "[A-Za-z]{3}" : undefined}
              title={name === "currency" ? "A 3-letter code such as USD" : undefined}
              defaultValue={filters[name] ?? ""}
            />
          </label>
        ))}
        {!before && <Button type="submit">Filter</Button>}
      </div>
    </form>
  );
}
