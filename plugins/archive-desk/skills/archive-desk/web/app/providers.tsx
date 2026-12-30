"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createContext, useState } from "react";

/** @constant 静态构建时内嵌的客户端图标，按归档来源标识查找 */
export const ClientIcons = createContext<Record<string, string>>({});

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
