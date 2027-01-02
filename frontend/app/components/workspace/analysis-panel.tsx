"use client";
import { TaskProgress } from "@/components/ui/task-progress";

import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BrainCircuit } from "lucide-react";
import { HostTask } from "@/components/host-task";
import { read } from "@/api";

/** @function 汇总清理分析的全库覆盖进度，知识提炼沿用已有任务进度
 * @param props 分析类型及清理页提供的建议数量和批量核对入口
 * @return 分析汇总、可用操作和任务创建入口
 */
export function AnalysisPanel(props: {
  kind: "knowledge" | "cleanup";
  cleanup?: {
    suggestionCount?: number;
    reviewCount?: number;
    keepCount?: number;
    last?: string;
  };
}) {
  const knowledge = props.kind === "knowledge";
  const action = knowledge ? "提炼" : "分析";
  const title = knowledge ? "知识提炼" : "清理分析";
  const client = useQueryClient();
  // 订阅 HostTask 的同一份任务快照，创建任务和轮询均由子组件负责。
  const { data: task, isError: taskError } = useQuery({
    queryKey: ["handoff", props.kind],
    queryFn: ({ signal }) => read("handoff", { kind: props.kind }, signal),
    enabled: false,
  });
  const { data, error } = useQuery({
    queryKey: ["review-status", props.kind],
    queryFn: ({ signal }) =>
      read("review-status", { kind: props.kind }, signal),
    refetchInterval:
      task?.state === "running" && (!knowledge || !task.full) ? 5000 : false,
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
  /** @computed 永远按当前版本成功保存数计算全库覆盖率，重做时保留旧结果 */
  const analyzed = data ? data.total - data.pending : 0;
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
  /** @computed 清理覆盖率包含尚未建立摘要索引的在库会话 */
  const total = knowledge
    ? (full?.total ?? data.total)
    : (data.libraryTotal ?? data.total);
  const done = knowledge ? (full?.done ?? analyzed) : analyzed;
  const running = !taskError && task?.state === "running";
  return (
    <section className="analysis-panel">
      {(!knowledge || !data.total || task) && (
        <>
          <div className="hub-row">
            <BrainCircuit size={20} className="text-accent" />
            <h2>
              AI {title}
              {knowledge &&
                (full
                  ? task?.retry
                    ? " · 失败项重试"
                    : task?.limited
                      ? " · 指定范围"
                      : " · 全量"
                  : " · 增量")}
            </h2>
            <span className="ml-auto text-xs tabular-nums">
              {knowledge && full && "本次"}已{action} {done.toLocaleString()} /{" "}
              {total.toLocaleString()}{" "}
              {!knowledge &&
                total > 0 &&
                " · " + Math.floor((done * 100) / total) + "%"}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <TaskProgress
              compact
              label={knowledge ? `${title}进度` : "全库清理分析进度"}
              done={done}
              total={total || 1}
            />
            {knowledge && running && (
              <span
                role="status"
                className="shrink-0 text-xs font-medium text-accent"
              >
                AI 处理中
              </span>
            )}
          </div>
        </>
      )}
      {!knowledge && (
        <dl className="grid grid-cols-2 sm:grid-cols-5 gap-2 border-y border-line py-3">
          {[
            ["未分析", total - analyzed],
            ["已分析", analyzed],
            ["建议保留", props.cleanup?.keepCount],
            ["待复核", props.cleanup?.reviewCount],
            ["建议清理", props.cleanup?.suggestionCount],
          ].map(([label, count]) => (
            <div className="min-w-0" key={label}>
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="mt-1 text-lg font-semibold tabular-nums">
                {count?.toLocaleString() ?? "—"}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {props.cleanup?.last && (
        <p className="text-xs text-muted">
          最近分析 {props.cleanup.last.replace("T", " ").slice(0, 16)}
        </p>
      )}
      {/* 任务始终挂载以保持轮询。等待复制、失败和暂停等需要操作的状态直接展开。 */}
      <details
        open={
          !knowledge ||
          (!running &&
            (!data.total ||
              !!error ||
              taskError ||
              !task ||
              ["waiting", "paused", "failed", "stale"].includes(
                task?.state ?? ""
              )))
        }
      >
        <summary>
          {knowledge ? (running ? "任务详情" : "AI 任务") : "分析任务"}
          {!running &&
            (task?.state === "expired"
              ? " · 任务已过期"
              : task?.state === "done"
                ? " · 已完成"
                : task?.state === "cancelled"
                  ? " · 已取消"
                  : null)}
          {knowledge &&
            !running &&
            !!pending &&
            " · 待" + action + " " + pending.toLocaleString() + " 条"}
        </summary>
        {knowledge && running && (
          <time className="text-xs text-muted">更新时间 {task.at}</time>
        )}
        {(!data.total || (knowledge && task)) && (
          <p className="text-muted text-xs mb-2">
            {full ? (
              <>
                本次剩余 {pending?.toLocaleString()} 条。
                {!!task?.failedCount &&
                  `失败 ${task.failedCount} 条，请在任务中心处理。`}
                {pending !== 0 &&
                  (full.tokens === undefined
                    ? "暂无法估算剩余输入。"
                    : `预计剩余输入约 ${full.tokens.toLocaleString()} Token。`)}
                按创建任务时锁定的范围重新{action}，仅更新{title}结果。
              </>
            ) : !data.total ? (
              "请先同步会话或更新索引。"
            ) : pending ? (
              <>
                待{action} {pending.toLocaleString()} 条，预计输入约{" "}
                {data.tokens.toLocaleString()}{" "}
                Token。已完成版本自动跳过，不受下方筛选影响。
              </>
            ) : (
              `当前会话都已${action}。新增或更新会话后再继续。`
            )}
          </p>
        )}
        {(!knowledge || !!data.total) && (
          <HostTask
            kind={props.kind}
            completed={knowledge ? !data.pending : analyzed === total}
            progressInParent
            cleanupTotal={knowledge ? undefined : total}
          />
        )}
      </details>
      {error && <p role="alert">{error.message}</p>}
    </section>
  );
}
