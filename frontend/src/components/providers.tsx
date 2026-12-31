"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";
import { shouldRetry } from "@/lib/queries";
import { redirectIfSignedOut } from "@/lib/session";

export function Providers({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [client] = useState(() => {
    const onError = (error: unknown) => redirectIfSignedOut(error, (path) => router.replace(path));
    return new QueryClient({
      queryCache: new QueryCache({ onError }),
      mutationCache: new MutationCache({ onError }),
      defaultOptions: { queries: { retry: shouldRetry } },
    });
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
