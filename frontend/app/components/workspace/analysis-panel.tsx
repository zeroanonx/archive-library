"use client";
import { TaskProgress } from "@/components/ui/task-progress";

import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BrainCircuit } from "lucide-react";
import { HostTask } from "@/components/host-task";
import { read } from "@/api";

/** @function 展示本库有效版本的宿主回写进度。模型由用户在客户端选择，网页只读取计数
 * @param props 当前页面对应的全库任务
 * @return 复核范围、进度及宿主交接入口
 */
export function AnalysisPanel(props: { kind: "knowledge" | "cleanup" }) {
  const client = useQueryClient();
  const { data, error } = useQuery({
    queryKey: ["review-status"],
    queryFn: ({ signal }) => read("review-status", {}, signal),
    refetchInterval: () =>
      client.getQueryData<{ state: string }>(["handoff", props.kind])?.state ===
      "running"
        ? 5000
        : false,
  });
  const pending = data?.pending;
  useEffect(() => {
    if (pending !== undefined)
      for (const key of ["cleanup", "insights", "dashboard"])
        void client.invalidateQueries({ queryKey: [key] });
  }, [pending, client]);
  if (!data)
    return error ? (
      <p role="alert">{error.message}</p>
    ) : (
      <TaskProgress label="正在读取复核进度" />
    );
  const done = data.total - data.pending;
  return (
    <section className="hub-card">
      <div className="hub-row">
        <BrainCircuit size={20} className="text-accent" />
        <h2>AI 增量复核</h2>
        <span className="ml-auto tabular-nums">
          已复核 {done} / {data.total}
        </span>
      </div>
      <TaskProgress
        compact
        label="全库复核进度"
        done={done}
        total={data.total || 1}
      />{" "}
      <p className="text-muted">
        {!data.total ? (
          "请先在知识中心更新索引。"
        ) : pending ? (
          <>
            增量待复核 {pending} 条，预计输入约 {data.tokens.toLocaleString()}{" "}
            Token。已完成版本自动跳过，不受下方筛选影响。仅检查指定会话请用「会话操作」。
          </>
        ) : (
          "当前索引都已复核。新增或更新会话后再继续。"
        )}
      </p>
      {!!data.total && (
        <HostTask kind={props.kind} completed={!pending} progressInParent />
      )}
      {error && <p role="alert">{error.message}</p>}
    </section>
  );
}
