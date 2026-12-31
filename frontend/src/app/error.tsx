"use client";

import { Button } from "@/components/ui";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="mx-auto max-w-md p-8">
      <h1 className="text-lg font-semibold">This page stopped working</h1>
      <p className="mt-2 mb-4">Your saved data is not affected.</p>
      <Button onClick={reset}>Try again</Button>
    </main>
  );
}
