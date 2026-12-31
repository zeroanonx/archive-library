"use client";
import { useFilteredList } from "@/components/workspace/list-filters";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { useAction } from "@/hooks";
import { labels, HostTask } from "@/components/host-task";
import { TaskProgress } from "@/components/ui/task-progress";
/** @enum 任务暂停仅阻止后续按票据回写，不能中断外部客户端 */
const states: Record<string, string> = {
  running: "处理中",
  waiting: "等待接收",
  paused: "已暂停",
  stale: "状态待确认",
  cancelled: "已取消",
  done: "已完成",
  failed: "未完成",
};
/** @function 跟踪未过期的交接任务，离开页面停止轮询
 * @return 复核进度、恢复指令和最近报告
 */
export default function Jobs() {
  const job = useAction();
  const query = useQuery({
    queryKey: ["jobs"],
    queryFn: ({ signal }) => read("jobs", {}, signal),
    refetchInterval: 3500,
    refetchOnWindowFocus: "always",
  });
  const list = useFilteredList(query.data?.rows || [], {
    placeholder: "搜索任务或报告",
    text: (r) => [labels[r.kind as keyof typeof labels], r.report],
    fields: { 任务状态: (r) => states[r.state] || r.state },
  });
  return (
    <>
      <p className="text-muted">
        这里显示有效期内的任务。暂停或取消会阻止后续票据回写，外部 AI
        仍需在客户端停止。恢复后重新发送指令，已保存的增量结果保留。
      </p>
      {(job.isPending || query.isLoading) && (
        <TaskProgress label="正在同步任务" />
      )}
      {(job.error || query.error) && (
        <p role="alert">{(job.error || query.error)?.message}</p>
      )}
      {query.data?.rows.length === 0 && <p>暂无有效任务</p>}
      {!!query.data?.rows.length && list.controls}
      {list.active && !list.matched.length && <p>暂无匹配任务</p>}
      {list.page.map((r) => (
        <div key={r.kind} className="hub-card">
          <div className="hub-row">
            <b>{labels[r.kind as keyof typeof labels]}</b>
            <span className="hub-pill">{states[r.state]}</span>
            <time className="ml-auto text-xs text-muted">{r.at}</time>
          </div>
          {r.state === "stale" && (
            <p role="status">
              超过 5 分钟未收到进展，AI 可能已暂停或结束。收到回执后会自动更新。
            </p>
          )}
          {(r.state === "running" ||
            r.state === "done" ||
            (r.total !== undefined && r.total > 0 && r.done !== undefined)) && (
            <TaskProgress
              label={r.full ? "全量复核" : "任务进度"}
              total={r.total}
              done={r.done}
              finished={r.state === "done"}
              awaitingCounts={r.state === "running"}
            />
          )}
          {r.tokens !== undefined && (
            <span className="text-xs text-muted">
              预计剩余输入约 {r.tokens.toLocaleString()} Token
            </span>
          )}
          {r.report && <p className="whitespace-pre-wrap">{r.report}</p>}
          <div className="hub-row">
            {Object.entries({
              pause: "暂停",
              resume: "恢复",
              cancel: "取消任务",
            }).map(
              ([mode, label]) =>
                (mode === "pause"
                  ? ["running", "stale"].includes(r.state)
                  : mode === "resume"
                    ? ["paused", "failed"].includes(r.state)
                    : !["done", "cancelled"].includes(r.state)) && (
                  <button
                    className="act"
                    key={mode}
                    disabled={job.isPending}
                    onClick={() =>
                      job.mutate({
                        action: "job_control",
                        mode,
                        kind: r.kind,
                        expires: r.expires,
                      })
                    }
                  >
                    {label}
                  </button>
                )
            )}
          </div>
          {r.state === "waiting" && (
            <details>
              <summary>继续执行</summary>
              <HostTask kind={r.kind as keyof typeof labels} />
            </details>
          )}
          {!!r.history?.length && (
            <details>
              <summary>历史报告 · {r.history.length}</summary>
              {r.history.map((h, i) => (
                <p className="mt-3 whitespace-pre-wrap" key={i}>
                  {h.at} · {states[h.state]}　{h.report}
                </p>
              ))}
            </details>
          )}
        </div>
      ))}
      {list.pager}
    </>
  );
}
