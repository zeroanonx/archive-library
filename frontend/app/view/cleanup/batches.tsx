"use client";
import { ArrowLeft } from "lucide-react";
import { useFilteredList } from "@/components/workspace/list-filters";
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

/** *********************************** S 批次记录 **************************************** */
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

/** @function 批次列表和详情共享轮询结果，返回时保留筛选与页码
 * @param props 清理页持续订阅的历史查询
 * @return 每批处理概况或当前批次的回执和操作
 */
export function CleanupBatches({
  query,
}: {
  query: ReturnType<typeof useCleanupHistory>;
}) {
  const job = useAction();
  const [selected, select] = useState<string>();
  const rows = query.data?.rows ?? [];
  const list = useFilteredList(rows, {
    placeholder: "搜索批次、日期或状态",
    text: (r) => [
      r.id,
      r.at,
      names[r.state],
      r.kind === "review" ? "AI 复核" : "建议清理",
    ],
    fields: {
      批次类型: (r) => (r.kind === "review" ? "AI 复核" : "建议清理"),
      处理状态: (r) => names[r.state],
    },
  });
  if (query.error) return <p role="alert">{query.error.message}</p>;
  if (query.isLoading) return <TaskProgress label="读取批次" />;
  const r = rows.find((row) => row.id === selected);
  if (!r)
    return (
      <>
        {list.controls}
        {list.page.length ? (
          <div className="record-list">
            <table aria-label="批次记录">
              <thead>
                <tr>
                  <th className="w-28">批次类型</th>
                  <th className="w-40">创建时间</th>
                  <th className="w-24">状态</th>
                  <th className="w-24">处理进度</th>
                  <th>处理结果</th>
                  <th className="w-20 text-right">操作</th>
                </tr>
              </thead>
              <tbody>
                {list.page.map((row) => (
                  <tr key={row.id}>
                    <td className="font-medium">
                      {row.kind === "review" ? "AI 复核" : "建议清理"}
                    </td>
                    <td className="text-muted tabular-nums">{row.at}</td>
                    <td>
                      <span
                        className="file-state"
                        data-done={row.state === "done"}
                      >
                        {names[row.state]}
                      </span>
                    </td>
                    <td className="tabular-nums">
                      {row.done} / {row.total}
                    </td>
                    <td>
                      <div className="hub-row text-xs text-muted">
                        {Object.entries(row.counts).map(([k, v]) => (
                          <span key={k}>
                            {names[k]} {v}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <button
                        className="record-open"
                        onClick={() => select(row.id)}
                      >
                        详情
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="hub-empty">
            {rows.length ? "没有匹配的批次" : "暂无批次记录"}
          </p>
        )}
        {list.pager}
      </>
    );
  const active = !!r.prompt || r.state === "paused";
  return (
    <>
      <div className="hub-row">
        <button className="act" autoFocus onClick={() => select(undefined)}>
          <ArrowLeft size={15} />
          返回批次
        </button>
        <h2>{r.kind === "review" ? "AI 复核" : "建议清理"}</h2>
        <span className="text-muted">{r.at}</span>
        <span className="file-state" data-done={r.state === "done"}>
          {names[r.state]}
        </span>
        <span>
          {r.done} / {r.total}
        </span>
      </div>
      {job.error && <p role="alert">{job.error.message}</p>}
      {active && (
        <TaskProgress label="批次进度" done={r.done} total={r.total} />
      )}
      <div className="hub-row">
        {Object.entries(r.counts).map(([k, v]) => (
          <span className="hub-pill" key={k}>
            {names[k]} {v}
          </span>
        ))}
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
        <div className="ml-auto">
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
      </div>
      <BatchItems key={r.id} {...r} standalone />
    </>
  );
}
/** *********************************** E 批次记录 **************************************** */
/** *********************************** S 逐项回执 **************************************** */
/** @function 批次详情直接显示回执，任务中心在展开时才加载
 * @param props 批次标识、进度、有效决定数和独立展示标记
 * @return 可搜索和分页的回执表
 */
export function BatchItems(props: {
  id: string;
  suggested: number;
  done: number;
  owned: number;
  standalone?: boolean;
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
    enabled: props.standalone || open,
  });
  const list = useFilteredList(query.data?.items ?? [], {
    placeholder: "搜索会话 ID、原因或处理说明",
    text: (i) => [i.id, i.reason, i.detail, i.n],
    fields: {
      处理结果: (i) => names[i.result ?? "pending"],
      清理范围: (i) => names[i.scope],
    },
  });
  const content = (
    <div className="space-y-3">
      {query.error && <p role="alert">{query.error.message}</p>}
      {query.isLoading && <TaskProgress label="读取批次" />}
      {query.data && (
        <>
          {list.controls}
          {list.page.length ? (
            <div className="record-list">
              <table aria-label="处理回执">
                <thead>
                  <tr>
                    <th className="w-16">序号</th>
                    <th className="w-[30%]">会话 ID</th>
                    <th className="w-24">清理范围</th>
                    <th>建议与说明</th>
                    <th className="w-28 text-right">处理结果</th>
                  </tr>
                </thead>
                <tbody>
                  {list.page.map((i) => (
                    <tr key={i.n}>
                      <td className="text-muted">#{i.n}</td>
                      <td className="font-mono text-xs select-all">{i.id}</td>
                      <td>{names[i.scope]}</td>
                      <td>
                        {i.suggestion && <b>{names[i.suggestion]} </b>}
                        {[i.reason, i.detail].filter(Boolean).join(" · ") ||
                          (!i.suggestion && "—")}
                      </td>
                      <td>
                        {names[i.result ?? "pending"]}
                        {i.result &&
                          ["trash", "partial", "keep"].includes(i.result) &&
                          !i.owned && (
                            <small className="block text-muted">已解除</small>
                          )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="hub-empty">暂无匹配回执</p>
          )}
          {list.pager}
        </>
      )}
    </div>
  );
  return props.standalone ? (
    content
  ) : (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>查看全部建议与处理结果</summary>
      {open && content}
    </details>
  );
}
/** *********************************** E 逐项回执 **************************************** */
