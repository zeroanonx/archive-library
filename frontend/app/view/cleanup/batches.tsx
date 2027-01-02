"use client";
import { TaskActions } from "@/components/task-actions";
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { read } from "@/api";
import { useAction } from "@/hooks";
import { TaskProgress } from "@/components/ui/task-progress";

/** @enum 批次状态与逐条执行回执的展示文案 */
const names: Record<string, string> = {
  waiting: "等待领取",
  running: "进行中",
  paused: "已暂停",
  expired: "已过期",
  done: "处理结束",
  cancelled: "已取消",
  undone: "已撤销",
  keep: "本版保留",
  trash: "整条回收",
  partial: "隐藏段落",
  skip: "暂时跳过",
  stale: "需重新核对",
  failed: "失败",
  pending: "未处理",
  review: "待复核",
};

/** @hooks 清理页与任务中心共享批次轮询，进度变化时刷新候选与阅读版，卸载后停止轮询
 * @return 批次历史查询状态
 */
export function useCleanupHistory() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["cleanup-history"],
    queryFn: ({ signal }) => read("cleanup-history", {}, signal),
    refetchInterval: (q) =>
      q.state.data?.rows.some((r) => r.prompt) ? 3500 : 15000,
  });
  const last = useRef<string>(undefined);
  /** @computed 只在宿主推进或结束批次后刷新，不随定时查询重复刷新全库 */
  const progress = query.data?.rows
    .map((r) => [r.id, r.done, r.state].join("/"))
    .join(",");
  useEffect(() => {
    if (progress === undefined) return;
    if (last.current !== undefined && last.current !== progress) {
      for (const key of [
        "cleanup",
        "review-status",
        "messages",
        "dashboard",
        "sessions",
        "overview",
        "insights",
      ])
        void client.invalidateQueries({ queryKey: [key] });
    }
    last.current = progress;
  }, [progress, client]);
  return query;
}

/** @function 清理页展示批次进度，领取和取消统一在任务中心处理
 * @return 任务中心入口、逐项回执与撤销操作
 */
export function CleanupBatches() {
  const query = useCleanupHistory();
  const job = useAction();
  if (query.error) return <p role="alert">{query.error.message}</p>;
  const rows = query.data?.rows ?? [];
  if (!rows.length) return null;
  return (
    <div className="space-y-3">
      {job.error && <p role="alert">{job.error.message}</p>}
      {rows.map((r) => {
        const active = !!r.prompt || r.state === "paused";
        return (
          <details key={r.id} open={active} className="hub-card">
            <summary className="cursor-pointer">
              {r.kind === "review" ? "AI 复核" : "建议清理"} · {names[r.state]}{" "}
              · {r.done}/{r.total} · {r.at}
            </summary>
            {active && (
              <TaskProgress label="批次进度" done={r.done} total={r.total} />
            )}
            <div className="hub-row text-sm">
              {Object.entries(r.counts).map(([k, v]) => (
                <span key={k}>
                  {names[k]} {v}
                </span>
              ))}
            </div>
            {r.prompt && (
              <TaskActions
                operation={{ action: "deliver_task", ids: [r.queueId] }}
              />
            )}
            {r.delegatePrompt && (
              <p>
                本批次已保存 {r.suggested} 条建议，剩余 {r.total - r.done} 条。
              </p>
            )}
            <div className="hub-row">
              {!active && r.owned > 0 && (
                <button
                  className="act"
                  disabled={job.isPending}
                  onClick={() => {
                    if (
                      window.confirm(
                        "撤销本批次仍生效的决定？将恢复回收的会话、隐藏段落及本版保留标记的原状态。"
                      )
                    )
                      job.mutate({ action: "cleanup_undo", id: r.id });
                  }}
                >
                  撤销本批次
                </button>
              )}
            </div>
            <BatchItems
              suggested={r.suggested}
              id={r.id}
              done={r.done}
              owned={r.owned}
            />
          </details>
        );
      })}
    </div>
  );
}

/** @function 展开批次时按进度读取逐项回执，避免每次轮询拉取全部历史
 * @param props 当前批次、建议数、处理数和仍可撤销的决定数
 * @return 本批次每个编号的处理结果
 */
export function BatchItems(props: {
  id: string;
  suggested: number;
  done: number;
  owned: number;
}) {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: [
      "cleanup-items",
      props.id,
      props.suggested,
      props.done,
      props.owned,
    ],
    queryFn: ({ signal }) => read("cleanup-items", { batch: props.id }, signal),
    enabled: open,
  });
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>查看全部建议与处理结果</summary>
      <div className="max-h-64 overflow-auto text-xs">
        {query.error && <p role="alert">{query.error.message}</p>}
        {query.isLoading && <TaskProgress label="读取批次" />}
        {query.data?.items.map((i) => (
          <p key={i.n} className="py-1 wrap-anywhere">
            {i.n} · {i.id}{" "}
            {i.suggestion && (
              <span>
                {" "}
                · 建议{names[i.suggestion]}（{i.reason}）
              </span>
            )}{" "}
            · {names[i.scope]} · {names[i.result ?? "pending"]} {i.detail}{" "}
            {i.result &&
            ["trash", "partial", "keep"].includes(i.result) &&
            !i.owned
              ? "（已解除）"
              : ""}
          </p>
        ))}
      </div>
    </details>
  );
}
