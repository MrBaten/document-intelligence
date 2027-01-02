"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { currentUser } from "@/lib/queries";

const SECTIONS = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/documents", label: "Documents" },
  { href: "/invoices", label: "Invoices" },
  { href: "/search", label: "Search" },
  { href: "/compare", label: "Compare" },
  { href: "/ask", label: "Ask" },
];

export function AppHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const client = useQueryClient();
  const user = useQuery(currentUser);
  const signOut = useMutation({
    mutationFn: () => api("/auth/logout", { method: "POST" }),
    onSuccess: () => {
      sessionStorage.clear();
      router.replace("/login");
      client.clear();
    },
  });

  return (
    <header className="border-b border-edge bg-surface">
      <div className="mx-auto flex max-w-[110rem] flex-wrap items-center justify-between gap-x-2 px-3 sm:px-4">
        <nav aria-label="Main" className="-ml-1.5 flex flex-wrap sm:-ml-3">
          {SECTIONS.map(({ href, label }) => {
            const current = pathname === href || pathname.startsWith(`${href}/`);
            return (
              <Link
                key={href}
                href={href}
                aria-current={current ? "page" : undefined}
                className={`border-b-2 px-1.5 py-2.5 sm:px-3 ${
                  current ? "border-ink font-semibold" : "border-transparent hover:border-line"
                }`}
              >
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="flex items-center gap-4 py-1.5 text-muted">
          {signOut.isError && (
            <span role="alert" className="text-bad">
              Sign out failed
            </span>
          )}
          <span className="hidden sm:inline">{user.data?.email}</span>
          <button
            type="button"
            className="link"
            disabled={signOut.isPending}
            onClick={() => signOut.mutate()}
          >
            Sign out
          </button>
        </div>
      </div>
    </header>
  );
}
