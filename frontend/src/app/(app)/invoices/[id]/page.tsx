import type { Metadata } from "next";
import { InvoiceReview } from "@/components/review/invoice-review";

export const metadata: Metadata = { title: "Review invoice" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <InvoiceReview key={id} id={id} />;
}
