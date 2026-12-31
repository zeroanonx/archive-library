"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

import { ClientIcons } from "@/stores";

export function Providers({
  children,
  clientIcons,
}: {
  children: React.ReactNode;
  clientIcons: Record<string, string>;
}) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: false,
            refetchOnWindowFocus: false,
            gcTime: 0,
          },
        },
      })
  );

  return (
    <QueryClientProvider client={queryClient}>
      <ClientIcons.Provider value={clientIcons}>
        {children}
      </ClientIcons.Provider>
    </QueryClientProvider>
  );
}
