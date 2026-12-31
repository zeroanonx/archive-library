"use client";
import { TaskProgress } from "@/components/ui/task-progress";

import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BrainCircuit } from "lucide-react";
import { HostTask } from "@/components/host-task";
import { read } from "@/api";

/** @function 展示本库有效版本的宿主回写进度。模型由用户在客户端选择，网页只读取计数
 * @param props 当前页面对应的全库任务
 * @return 任务范围、进度及宿主交接入口
 */
export function AnalysisPanel(props: { kind: "knowledge" | "cleanup" }) {
  const knowledge = props.kind === "knowledge";
  const action = knowledge ? "提炼" : "分析";
  const title = knowledge ? "知识提炼" : "清理分析";
  const client = useQueryClient();
  // 订阅 HostTask 的同一份任务快照，生成指令和轮询均由子组件负责。
  const { data: task } = useQuery({
    queryKey: ["handoff", props.kind],
    queryFn: ({ signal }) => read("handoff", { kind: props.kind }, signal),
    enabled: false,
  });
  const { data, error } = useQuery({
    queryKey: ["review-status", props.kind],
    queryFn: ({ signal }) =>
      read("review-status", { kind: props.kind }, signal),
    refetchInterval: task?.state === "running" && !task.full ? 5000 : false,
  });
  // 全量任务按本次回写位置计数，历史已处理的版本也要重新处理。
  const full =
    (task?.full || task?.retry) &&
    task.state !== "cancelled" &&
    task.total !== undefined &&
    task.done !== undefined
      ? { total: task.total, done: task.done, tokens: task.tokens }
      : undefined;
  const pending = full
    ? (task?.remaining ?? full.total - full.done)
    : data?.pending;
  useEffect(() => {
    if (pending !== undefined)
      for (const key of knowledge ? ["insights", "dashboard"] : ["cleanup"])
        void client.invalidateQueries({ queryKey: [key] });
  }, [pending, client, knowledge]);
  if (!data)
    return error ? (
      <p role="alert">{error.message}</p>
    ) : (
      <TaskProgress label={`正在读取${title}进度`} />
    );
  const total = full?.total ?? data.total;
  const done = full?.done ?? data.total - data.pending;
  return (
    <section className="hub-card">
      {(!data.total || task) && (
        <>
          <div className="hub-row">
            <BrainCircuit size={20} className="text-accent" />
            <h2>
              AI {title} ·{" "}
              {full
                ? task?.retry
                  ? "失败项重试"
                  : task?.limited
                    ? "指定范围"
                    : "全量"
                : "增量"}
            </h2>
            <span className="ml-auto tabular-nums">
              {full && "本次"}已{action} {done} / {total}
            </span>
          </div>
          <TaskProgress
            compact
            label={`${title}进度`}
            done={done}
            total={total || 1}
          />
          <p className="text-muted">
            {full ? (
              <>
                本次剩余 {pending} 条。
                {!!task?.failedCount &&
                  `失败 ${task.failedCount} 条，请在任务中心处理。`}
                {pending !== 0 &&
                  (full.tokens === undefined
                    ? "暂无法估算剩余输入。"
                    : `预计剩余输入约 ${full.tokens.toLocaleString()} Token。`)}
                按生成指令时锁定的范围重新{action}，仅更新{title}结果。
              </>
            ) : !data.total ? (
              "请先同步会话或更新索引。"
            ) : pending ? (
              <>
                待{action} {pending} 条，预计输入约{" "}
                {data.tokens.toLocaleString()}{" "}
                Token。已完成版本自动跳过，不受下方筛选影响。
                {!knowledge && "仅分析指定会话请用「会话操作」。"}
              </>
            ) : (
              `当前会话都已${action}。新增或更新会话后再继续。`
            )}
          </p>
        </>
      )}
      {!!data.total && (
        <HostTask
          kind={props.kind}
          completed={!data.pending}
          progressInParent
        />
      )}
      {error && <p role="alert">{error.message}</p>}
    </section>
  );
}
