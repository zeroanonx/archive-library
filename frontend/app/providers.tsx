"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { ToastProvider } from "@/components/ui/toast";
import { ClientIcons } from "@/stores";

export function Providers({
  children,
  clientIcons,
}: {
  children: React.ReactNode;
  clientIcons: Record<string, string>;
}) {
  // 全站共用快捷键，不干扰输入法和模态框。
  useEffect(() => {
    const navigate = (e: KeyboardEvent) => {
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key.toLowerCase() === "k" &&
        !e.isComposing &&
        !document.querySelector("dialog[open]")
      ) {
        e.preventDefault();
        if (location.pathname === "/workspace/explore")
          document
            .querySelector<HTMLInputElement>('[aria-label="检索全部知识"]')
            ?.focus();
        else location.assign("/workspace/explore");
      }
    };
    window.addEventListener("keydown", navigate);
    return () => window.removeEventListener("keydown", navigate);
  }, []);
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
        <ToastProvider>{children}</ToastProvider>
      </ClientIcons.Provider>
    </QueryClientProvider>
  );
}
