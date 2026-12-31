"use client";
import { TaskProgress } from "@/components/ui/task-progress";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { Management, type Panel } from "@/components/management/management";

/** @function 需要显示双行项目名或客户端的页面共享项目目录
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
    enabled: ["collect", "settings", "trash", "tools"].includes(panel),
  });
  if (library.error) return <p role="alert">{library.error.message}</p>;
  if (library.isLoading) return <TaskProgress label="正在读取目录" />;
  return <Management panel={panel} library={library.data} />;
}
