import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-md p-8">
      <h1 className="text-lg font-semibold">Page not found</h1>
      <p className="mt-2">
        <Link className="link" href="/documents">
          Go to documents
        </Link>
      </p>
    </main>
  );
}
