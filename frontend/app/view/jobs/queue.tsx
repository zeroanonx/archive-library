"use client";
import { Copy, History, MonitorPlay } from "lucide-react";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { useToast } from "@/components/ui/toast";
import { useAction } from "@/hooks";
import type { Responses } from "@/type";
import { BatchItems } from "@/view/cleanup/batches";
import { useFilteredList } from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { labels } from "@/components/host-task";
import { DocumentOriginal } from "@/components/document-original";
import { PublishUploads } from "@/components/publish-uploads";

/** @enum 统一展示网页任务、暂存文件和清理批次 */
const names: Record<string, string> = {
  ...labels,
  upload: "上传清理和提炼",
  review: "待复核",
  execute: "按清单执行清理",
};

/** @enum 本机已领取的后续任务仍按排队展示 */
const states: Record<string, string> = {
  waiting: "排队中",
  running: "进行中",
  stale: "状态待确认",
  paused: "已暂停",
  failed: "未完成",
  expired: "已过期",
  done: "已完成",
  undone: "已撤销",
  external: "等待外部接收",
};

/** *********************************** S 任务状态与操作 **************************************** */
/** @function 以票据指纹合并排队、执行和业务进度，上传暂存信息随页面轮询
 * @param props 同一知识库的任务、清理批次和领取快照，刷新失败时禁用写操作
 * @return 任务列表、领取操作和历史报告弹窗
 */
export function TaskQueue(props: {
  jobs: Responses["jobs"];
  queue: Responses["ai-queue"];
  batches: Responses["cleanup-history"]["rows"];
  stale: boolean;
}) {
  const { jobs, queue, batches } = props;
  const history = useRef<HTMLDialogElement>(null);
  const job = useAction();
  const notify = useToast();
  const [selected, select] = useState<string[]>([]);
  const [delegate, setDelegate] = useState("");
  const uploads = useQuery({
    queryKey: ["uploads", ""],
    queryFn: ({ signal }) => read("uploads", { q: "" }, signal),
    refetchInterval: 5000,
  });
  const records = jobs.rows.filter((r) => r.state !== "cancelled");
  /** @computed 已结束的普通任务与批次按时间合并，取消记录不进入历史 */
  const runs = [
    ...(jobs.runs ?? []),
    ...records.filter((r) => r.state === "done"),
    ...batches
      .filter((r) => ["done", "expired", "undone"].includes(r.state))
      .map((r) => ({ ...r, processed: r.done, elapsed: undefined })),
  ]
    .filter((r) => r.state !== "cancelled")
    .sort((a, b) => (b.at ?? "").localeCompare(a.at ?? ""));
  const ordinary = new Map(records.map((r) => [r.queueId, r]));
  const cleanup = new Map(batches.map((r) => [r.queueId, r]));
  // 本机串行领取时，仅队首正在运行。已领取和外部处理中任务不再提供勾选。
  const items = new Map([...queue.active, ...queue.rows].map((r) => [r.id, r]));
  for (const r of [...records, ...batches]) {
    if (
      r.queueId &&
      !items.has(r.queueId) &&
      ["waiting", "running", "stale", "paused", "failed"].includes(r.state)
    )
      items.set(r.queueId, { id: r.queueId, kind: r.kind, title: "" });
  }
  const pending = new Set(
    queue.rows.filter((r) => !r.handoff).map((r) => r.id)
  );
  const claimed = new Set(queue.active.map((r) => r.id));
  /** @computed 以本机领取顺序判定队首，未被领取的任务沿用业务状态 */
  const tasks = Array.from(items.values(), (r) => {
    const task = ordinary.get(r.id),
      batch = cleanup.get(r.id);
    const status = task?.state ?? batch?.state;
    const state = r.handoff
      ? r.handoff === "running"
        ? "running"
        : "external"
      : claimed.has(r.id)
        ? queue.active[0].id === r.id
          ? "running"
          : "waiting"
        : status === "waiting" && !pending.has(r.id)
          ? "external"
          : (status ?? "waiting");
    return { ...r, task, batch, state };
  })
    .filter(
      (r) => !["done", "cancelled", "expired", "undone"].includes(r.state)
    )
    .sort(
      (a, b) => Number(b.state === "running") - Number(a.state === "running")
    );
  const [tab, setTab] = useState("all");
  const visible = tasks.filter((r) => tab === "all" || r.state === tab);
  const list = useFilteredList(visible, {
    placeholder: "搜索任务名称或文件路径",
    text: (r) => [names[r.kind], r.title],
    fields: { 任务类型: (r) => names[r.kind] },
    onFilter: () => select([]),
  });
  const rows = list.matched.filter((r) => pending.has(r.id));
  const files = rows.filter((r) => r.kind === "upload");
  const active = queue.active;
  const chosen = rows.filter((r) => selected.includes(r.id));
  const review = chosen.find((r) => r.kind === "review");
  const busy = job.isPending || props.stale;
  const ids = chosen.map((r) => r.id);
  const delegated = delegate === review?.id;
  // 本机队首不可转交。勾选仅交接选中项，否则覆盖当前筛选的全部分页。
  const targets = chosen.length
    ? chosen
    : list.matched.filter(
        (r) =>
          pending.has(r.id) || (claimed.has(r.id) && r.id !== active[0]?.id)
      );
  const transferCount = targets.filter((r) => claimed.has(r.id)).length;
  const prompt =
    job.variables?.action === "queue_handoff" ? job.data?.prompt : undefined;
  const external =
    chosen.length === 1 &&
    !["upload", "review", "execute"].includes(chosen[0].kind)
      ? chosen[0]
      : undefined;
  /** @function 固定领取范围和复核权限，复制单条交接指令，剪贴板受限时保留手动复制入口 */
  function copyQueue() {
    const warning = [
      transferCount
        ? `将从本机队列转交 ${transferCount} 项尚未开始的任务。正在执行的任务不受影响。`
        : "",
      targets.some((r) => r.kind === "execute")
        ? "包含执行清理，将按预览回收整条会话或隐藏段落。"
        : "",
      delegated ? "已授权 AI 自主执行复核决定。" : "",
    ].filter(Boolean);
    if (
      warning.length &&
      !window.confirm(
        [...warning, `确认交接 ${targets.length} 项？`].join("\n")
      )
    )
      return;
    job.mutate(
      {
        action: "queue_handoff",
        ids: targets.map((r) => r.id),
        delegate: delegated,
        transfer: transferCount > 0,
      },
      {
        onSuccess: async (result) => {
          if (!result.prompt) return;
          select([]);
          setDelegate("");
          try {
            await navigator.clipboard.writeText(result.prompt);
            notify("已复制，请发送给接入完整 MCP 的 AI");
          } catch {
            notify("请展开领取指令手动复制", "error");
          }
        },
      }
    );
  }
  /** @function 只取消确认时列出的票据，全量包含其他分页和筛选外的有效任务
   * @param id 单条票据指纹，省略时取消全部
   */
  function cancel(id?: string) {
    const targets = id ? [id] : tasks.map((r) => r.id);
    if (
      !window.confirm(
        (id
          ? "取消这项任务？"
          : "取消全部 " +
            targets.length +
            " 项任务？包含筛选外和进行中的任务。") +
          "原件和已保存结果将保留。外部 AI 需在客户端停止。"
      )
    )
      return;
    job.mutate(
      { action: "cancel_tasks", ids: targets },
      {
        onSuccess: () =>
          select(selected.filter((key) => !targets.includes(key))),
      }
    );
  }
  return (
    <section className="job-queue space-y-3">
      <div className="hub-row border-b border-line">
        <div className="queue-tabs" role="group" aria-label="任务状态">
          {[
            "all",
            "waiting",
            "running",
            "paused",
            "stale",
            "failed",
            "external",
          ].map((key) => {
            const count =
              key === "all"
                ? tasks.length
                : tasks.filter((r) => r.state === key).length;
            if (!count && !["all", "waiting", "running", tab].includes(key))
              return null;
            return (
              <button
                key={key}
                aria-pressed={key === tab}
                onClick={() => {
                  setTab(key);
                  select([]);
                }}
              >
                {states[key] ?? "全部"} <span>{count}</span>
              </button>
            );
          })}
        </div>
        <button
          className="queue-link ml-auto"
          onClick={() => history.current?.showModal()}
        >
          <History size={14} />
          历史任务
        </button>
        <button
          className="queue-link hover:text-critical"
          disabled={props.stale || job.isPending || !tasks.length}
          onClick={() => cancel()}
        >
          全部取消
        </button>
      </div>
      {list.controls}
      {(!!rows.length || !!targets.length) && (
        <div className="queue-tools">
          <div className="hub-row text-xs text-muted pl-3 max-sm:pl-0">
            {!!rows.length && (
              <>
                <label className="inline-flex items-center gap-2 cursor-pointer text-ink text-[13px]">
                  <input
                    type="checkbox"
                    aria-label="全选可领取任务"
                    disabled={busy}
                    checked={chosen.length === rows.length}
                    ref={(node) => {
                      if (node)
                        node.indeterminate =
                          chosen.length > 0 && chosen.length < rows.length;
                    }}
                    onChange={(e) =>
                      select(e.target.checked ? rows.map((r) => r.id) : [])
                    }
                  />
                  全选
                </label>
                <span>
                  {chosen.length
                    ? "已选 " + chosen.length + " / " + rows.length + " 项"
                    : "可领取 " + rows.length + " 项"}
                </span>
                {!!files.length && files.length < rows.length && (
                  <button
                    className="queue-link"
                    disabled={busy}
                    onClick={() => select(files.map((r) => r.id))}
                  >
                    仅选上传文件 · {files.length}
                  </button>
                )}
              </>
            )}
            {external && (
              <button
                className="queue-link"
                disabled={busy}
                onClick={() =>
                  job.mutate({
                    action: "dispatch",
                    kind: external.kind,
                    id: external.id,
                  })
                }
              >
                允许宿主领取
              </button>
            )}
          </div>
          <div className="hub-row">
            {!!rows.length && (
              <>
                <button
                  className={chosen.length ? "act primary" : "act"}
                  disabled={
                    busy ||
                    !!active.length ||
                    !chosen.length ||
                    !queue.available
                  }
                  onClick={() =>
                    job.mutate(
                      {
                        action: "claim_tasks",
                        ids,
                        delegate: delegated,
                      },
                      {
                        onSuccess: () => {
                          select([]);
                          setDelegate("");
                        },
                      }
                    )
                  }
                >
                  <MonitorPlay /> 本机领取
                </button>
              </>
            )}
            <button
              className="act border-line bg-surface"
              disabled={busy || !targets.length}
              onClick={copyQueue}
              title="复制后发给已接入 Archive Desk 完整 MCP 的外部 AI，按顺序逐项领取"
            >
              <Copy />
              复制外部 AI 指令 · {chosen.length ? "已选" : "筛选内"}{" "}
              {targets.length} 项
            </button>
          </div>
        </div>
      )}
      {transferCount > 0 && (
        <p className="text-xs text-muted">
          外部交接包含 {transferCount} 项本机排队任务，正在执行的任务不会转交。
        </p>
      )}
      {!!rows.length && (!queue.available || !!chosen.length) && (
        <p className="text-xs text-muted">
          {queue.available
            ? "本机 Codex 将按顺序处理所选任务，内容可能发送到模型服务并计费。"
            : "未找到 Codex CLI，请复制指令交给外部 AI。"}
        </p>
      )}
      {prompt && (
        <details>
          <summary>查看 AI 领取指令</summary>
          <textarea
            className="field w-full min-h-36"
            aria-label="AI 领取指令"
            value={prompt}
            readOnly
            onFocus={(e) => e.target.select()}
          />
        </details>
      )}
      {review && (
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={delegate === review.id}
            onChange={(e) => setDelegate(e.target.checked ? review.id : "")}
          />
          委托 AI 执行本批剩余复核项（保留、回收或隐藏段落）。不勾选仅保存建议。
        </label>
      )}
      {chosen.some((r) => r.kind === "execute") && (
        <p className="text-critical">
          将按已预览清单回收整条会话或隐藏指定段落，不永久删除。
        </p>
      )}
      {(job.error || uploads.error) && (
        <p role="alert">{(job.error || uploads.error)?.message}</p>
      )}
      {!list.page.length && (
        <p className="hub-empty">
          {tasks.length ? "暂无匹配任务" : "暂无待处理任务"}
        </p>
      )}
      {!!list.page.length && (
        <div className="queue-records">
          <div className="queue-columns queue-head" aria-hidden="true">
            <span>任务名称</span>
            <span>状态</span>
            <span>处理进度</span>
            <span className="text-right">操作</span>
          </div>
          {list.page.map(({ id, kind, title, state, task, batch, handoff }) => {
            const running = state === "running";
            const control = batch
              ? { action: "cleanup_control", id: batch.id }
              : task
                ? { action: "job_control", kind, expires: task.expires }
                : null;
            const mode =
              batch?.prompt ||
              (task && ["running", "stale"].includes(task.state))
                ? "pause"
                : state === "paused"
                  ? "resume"
                  : state === "failed"
                    ? task?.failedCount && !task.remaining
                      ? "retry"
                      : "resume"
                    : null;
            const progress = task ?? batch;
            return (
              <article key={id} className="queue-columns" data-state={state}>
                <label className="flex min-w-0 items-center gap-2">
                  {pending.has(id) && (
                    <input
                      type="checkbox"
                      checked={selected.includes(id)}
                      disabled={busy}
                      onChange={(e) =>
                        select(
                          e.target.checked
                            ? [...selected, id]
                            : selected.filter((key) => key !== id)
                        )
                      }
                    />
                  )}
                  <span className="min-w-0">
                    <b
                      className="block truncate font-medium"
                      title={title || names[kind]}
                    >
                      {kind === "upload" ? title.split("/").pop() : names[kind]}
                    </b>
                    <span
                      className="block truncate text-xs text-muted"
                      title={title}
                    >
                      {kind === "upload"
                        ? [names[kind], ...title.split("/").slice(0, -1)].join(
                            " · "
                          )
                        : [title, progress?.at].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                </label>
                <span className="queue-state">
                  {handoff === "running"
                    ? "外部 AI 进行中"
                    : claimed.has(id) && !running
                      ? "已领取 · 排队中"
                      : states[state]}
                </span>
                <div className="queue-progress">
                  {running || !!progress?.total ? (
                    <TaskProgress
                      label={
                        batch
                          ? "批次进度"
                          : task?.retry
                            ? "失败项重试"
                            : task?.limited
                              ? "指定范围提炼"
                              : task?.full
                                ? kind === "knowledge"
                                  ? "全量知识提炼"
                                  : "全量清理分析"
                                : "任务进度"
                      }
                      done={progress?.done}
                      total={progress?.total}
                      awaitingCounts={running}
                    />
                  ) : (
                    <span className="text-xs text-muted">—</span>
                  )}
                </div>
                <div className="queue-actions">
                  {handoff === "waiting" && (
                    <button
                      className="queue-link"
                      disabled={busy}
                      onClick={() =>
                        job.mutate({ action: "release_handoff", id })
                      }
                    >
                      撤回交接
                    </button>
                  )}
                  {control && mode && (
                    <button
                      className="queue-link"
                      disabled={job.isPending || props.stale}
                      onClick={() => job.mutate({ ...control, mode })}
                    >
                      {mode === "pause"
                        ? "暂停"
                        : mode === "retry"
                          ? "仅重试失败项"
                          : "恢复"}
                    </button>
                  )}
                  <button
                    className="queue-link hover:text-critical"
                    disabled={job.isPending || props.stale}
                    onClick={() => cancel(id)}
                  >
                    取消任务
                  </button>
                </div>
                {task &&
                  (state === "stale" ||
                    !!task.elapsed ||
                    !!task.processed ||
                    !!task.failedCount ||
                    task.remaining !== undefined ||
                    task.tokens !== undefined) && (
                    <div className="queue-meta">
                      {state === "stale" && <span>超过 5 分钟未收到进展</span>}
                      {!!task.elapsed && (
                        <span>
                          用时 {Math.floor(task.elapsed / 60)} 分{" "}
                          {task.elapsed % 60} 秒
                        </span>
                      )}
                      {!!task.processed && (
                        <span>已保存 {task.processed} 条</span>
                      )}
                      {!!task.failedCount && (
                        <span>失败 {task.failedCount} 条</span>
                      )}
                      {task.remaining !== undefined && (
                        <span>剩余 {task.remaining} 条</span>
                      )}
                      {task.tokens !== undefined && (
                        <span>
                          预计输入约 {task.tokens.toLocaleString()} Token
                        </span>
                      )}
                    </div>
                  )}
                {batch && (
                  <div className="col-span-full text-xs space-y-2">
                    <p className="text-xs text-muted">
                      已建议 {batch.suggested} 条 · 剩余{" "}
                      {batch.total - batch.done} 条
                    </p>
                    <BatchItems {...batch} />
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
      {list.pager}
      <PublishUploads rows={uploads.data?.rows ?? []} />
      <dialog ref={history} className="upload-preview" aria-label="历史任务">
        <div className="hub-row pt-4">
          <h2>历史任务</h2>
          <button
            className="queue-link ml-auto"
            onClick={() => history.current?.close()}
          >
            关闭
          </button>
        </div>
        {!runs.length && !queue.results.length && (
          <p className="hub-empty">暂无历史任务</p>
        )}
        {runs.map((run, i) => (
          <div className="border-t border-line pt-3" key={i}>
            <div className="hub-row">
              <b>{names[run.kind]}</b>
              <span className="hub-pill">{states[run.state] || run.state}</span>
              <time className="ml-auto text-xs text-muted">{run.at}</time>
            </div>
            <div className="text-xs text-muted">
              已处理 {run.processed ?? "—"} · 用时 {run.elapsed ?? "—"} 秒
            </div>
          </div>
        ))}
        {!!queue.results.length && (
          <details>
            <summary className="cursor-pointer">
              本次服务执行报告（{queue.results.length}） ·{" "}
              {queue.results[0].status}
            </summary>
            {queue.results.map((r) => (
              <details className="py-2 wrap-anywhere" key={r.id}>
                <summary>
                  {names[r.kind]} {r.title} · {r.status}
                </summary>
                <p className="whitespace-pre-wrap">{r.report}</p>
                {Array.from(
                  new Set(r.report?.match(/documents:[a-f0-9]{64}/g))
                ).map((id) => (
                  <div key={id}>
                    {id.slice(0, 18)}… <DocumentOriginal id={id} />
                  </div>
                ))}
              </details>
            ))}
          </details>
        )}
      </dialog>
    </section>
  );
}

/** *********************************** E 任务状态与操作 **************************************** */
