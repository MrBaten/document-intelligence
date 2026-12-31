import { type ReactNode, Suspense } from "react";
import { AppHeader } from "@/components/app-header";
import { Loading } from "@/components/ui";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <a
        href="#main"
        className="absolute left-2 z-20 -translate-y-20 bg-surface px-3 py-1.5 focus:translate-y-2"
      >
        Skip to content
      </a>
      <AppHeader />
      <main id="main" tabIndex={-1} className="mx-auto max-w-[110rem] p-3 outline-none sm:p-4">
        <Suspense fallback={<Loading what="page" />}>{children}</Suspense>
      </main>
    </>
  );
}
