"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { manage, read } from "@/api";

/** *********************************** S 本机管理 **************************************** */
/** @hooks 在管理页共享只读概览，离开页面时由查询客户端中止请求
 * @return 当前库统计与操作日志
 */
export function useDashboard() {
  return useQuery({
    queryKey: ["dashboard"],
    queryFn: ({ signal }) => read("dashboard", {}, signal),
  });
}
/** @hooks 仅在手动提交成功后刷新当前管理数据，不自动重试写操作
 * @return 操作状态、结果和触发方法
 */
export function useAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: manage,
    retry: false,
    onSuccess: () => client.invalidateQueries(),
  });
}
/** *********************************** E 本机管理 **************************************** */
