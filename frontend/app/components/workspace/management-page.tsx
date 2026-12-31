"use client";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { Management, type Panel } from "@/components/management/management";

/** @function 仅收录和项目排除设置需要项目目录及客户端信息
 * @param props 独立管理页面类型
 * @return 当前页面操作或目录加载状态
 */
export default function ManagementPage({
  panel,
}: {
  panel: Exclude<Panel, "actions">;
}) {
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
    enabled: panel === "collect" || panel === "settings",
  });
  if (library.error) return <p role="alert">{library.error.message}</p>;
  if (library.isLoading) return <p role="status">正在读取目录…</p>;
  return <Management panel={panel} library={library.data} />;
}
