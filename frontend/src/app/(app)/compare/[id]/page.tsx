import type { Metadata } from "next";
import { ComparisonView } from "@/components/compare/comparison-view";

export const metadata: Metadata = { title: "Comparison" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ComparisonView key={id} id={id} />;
}
