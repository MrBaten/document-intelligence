import Link from "next/link";
import { Tag } from "@/components/ui";
import { formatAmount } from "@/lib/amount";
import { formatDate } from "@/lib/dates";
import { pageRange } from "@/lib/format";
import type { InvoiceSummary } from "@/lib/types";

const NONE = <span className="text-muted">–</span>;

export function InvoiceTable({ invoices }: { invoices: InvoiceSummary[] }) {
  return (
    <table className="data-table">
      <thead>
        <tr>
          <th scope="col">Invoice</th>
          <th scope="col" className="max-sm:hidden">
            Supplier
          </th>
          <th scope="col" className="max-xl:hidden">
            Customer
          </th>
          <th scope="col" className="number max-md:hidden">
            Date
          </th>
          <th scope="col" className="number">
            Total
          </th>
          <th scope="col" className="number max-lg:hidden">
            Pages
          </th>
          <th scope="col">Review</th>
        </tr>
      </thead>
      <tbody>
        {invoices.map((invoice) => (
          <tr key={invoice.id}>
            <td className="wrap-anywhere">
              <Link className="link font-medium" href={`/invoices/${invoice.id}`}>
                {invoice.invoice_number ?? "No number"}
              </Link>
              <div className="text-muted sm:hidden">{invoice.supplier_name ?? "No supplier"}</div>
              {invoice.invoice_date && (
                <div className="text-muted tabular-nums md:hidden">
                  {formatDate(invoice.invoice_date)}
                </div>
              )}
            </td>
            <td className="wrap-anywhere max-sm:hidden">{invoice.supplier_name ?? NONE}</td>
            <td className="wrap-anywhere max-xl:hidden">{invoice.customer_name ?? NONE}</td>
            <td className="number max-md:hidden">
              {invoice.invoice_date ? formatDate(invoice.invoice_date) : NONE}
            </td>
            <td className="number">
              {invoice.total ? (
                <>
                  <span className="text-muted">{invoice.currency}</span>{" "}
                  {formatAmount(invoice.total, invoice.currency)}
                </>
              ) : (
                NONE
              )}
            </td>
            <td className="number max-lg:hidden">
              {pageRange(invoice.page_start, invoice.page_end)}
            </td>
            <td>{invoice.needs_review && <Tag tone="warn">Needs review</Tag>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
