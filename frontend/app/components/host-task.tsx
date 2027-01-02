"use client";
import { SingleChoice } from "@/components/workspace/options";
import { TaskActions } from "@/components/task-actions";
import { useAction } from "@/hooks";
import { Source } from "@/components/workspace/controls";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { TaskProgress } from "@/components/ui/task-progress";
import { CircleAlert, CircleCheck } from "lucide-react";
import { read } from "@/api";
import type { Session } from "@/type";

/** @enum 与完整 MCP 的 archive_feedback.kind 对应，区分同一库的并行任务 */
export const labels = {
  ask: "向知识库提问",
  synthesis: "发现专题与变化时间线",
  remember: "整理长期记忆",
  audit: "检查知识冲突与时效",
  links: "发现跨来源项目关联",
  topic: "整理专题",
  memory: "提炼长期偏好与约定",
  taxonomy: "建议分类与标签",
  ocr: "识别归档图片文字",
  selection: "评估所选会话",
  cleanup: "智能清理",
  knowledge: "知识提炼",
  clients: "发现客户端",
  health: "诊断知识库",
  sensitive: "评估敏感信息风险",
  duplicates: "复核重复归档与图片",
  sync: "诊断同步异常",
  projects: "建议项目名称",
  weekly: "生成周报",
  candidates: "评估待收录会话",
};

/** @function 创建与当前库绑定的任务，跟踪宿主回执并刷新受影响的列表。离开页面由查询库停止轮询
 * @param props 任务种类，决定队列与刷新范围
 * @return 任务中心入口、执行状态和进度
 */
export function HostTask(props: {
  kind: keyof typeof labels;
  documents?: boolean;
  questionScope?: { ids: string[] } | { filters: Record<string, string> };
  initialQuestion?: string;
  completed?: boolean;
  /** 分析面板已展示任务名称、运行状态和进度，保留创建入口。 */
  progressInParent?: boolean;
  /** 清理页按所选范围复用交接入口，空库时禁用。 */
  cleanupTotal?: number;
  rows?: Pick<Session, "id" | "signature">[];
}) {
  const { kind } = props;
  const decide = useAction();
  const [analysisMode, setAnalysisMode] = useState("incremental");
  const [draft, setDraft] = useState(false);
  const canDraft = kind === "ask";
  const [question, setQuestion] = useState(props.initialQuestion || "");
  const operation = kind === "knowledge" ? "知识提炼" : "清理分析";
  const client = useQueryClient();
  const {
    data: latest,
    error,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["handoff", kind],
    queryFn: ({ signal }) => read("handoff", { kind }, signal),
    // 其他页面也能恢复或重新发起任务，静止时降频并在返回前台时立即核对。
    refetchOnWindowFocus: "always",
    refetchInterval: (q) =>
      ["waiting", "running", "paused", "stale"].includes(
        q.state.data?.state ?? ""
      )
        ? 3500
        : 15000,
  });
  // 仅展示与当前选择及版本一致的任务状态。
  const rows = props.rows?.map(({ id, signature }) => ({ id, signature }));
  const data =
    props.rows && JSON.stringify(rows) !== JSON.stringify(latest?.rows)
      ? undefined
      : latest;
  const request = {
    action: "host_begin",
    kind,
    rows: props.documents ? undefined : rows,
    documents: props.documents ? rows : undefined,
    full: !!props.documents,
    question: kind === "ask" ? question : undefined,
    questionScope: props.questionScope,
    draft: canDraft && draft,
  };
  const state = error ? undefined : data?.state;
  const active = state === "waiting" || state === "running";
  const needsRetry = state === "failed" && !!data?.failedCount;
  useEffect(() => {
    if (!state || state === "idle" || state === "waiting") return;
    if (kind === "cleanup" || kind === "knowledge" || kind === "selection") {
      const domain = kind === "selection" ? "cleanup" : kind;
      void client.invalidateQueries({ queryKey: ["review-status", domain] });
      if (state !== "running") {
        void client.invalidateQueries({
          queryKey: [domain === "cleanup" ? "cleanup" : "insights"],
        });
        if (domain === "cleanup")
          void client.invalidateQueries({ queryKey: ["messages"] });
        if (domain === "knowledge")
          for (const key of ["dashboard", "sessions", "explore", "facets"])
            void client.invalidateQueries({ queryKey: [key] });
      }
      return;
    }
    const keys =
      kind === "projects"
        ? ["library"]
        : kind === "clients"
          ? ["clients", "library"]
          : [];
    for (const key of keys) void client.invalidateQueries({ queryKey: [key] });
  }, [state, kind, client]);
  const review =
    kind === "selection" || kind === "knowledge" || kind === "cleanup";
  const cleanup = props.cleanupTotal !== undefined;
  const canBegin =
    !error && !active && !needsRetry && state !== "paused" && state !== "stale";
  return (
    <div className="space-y-2 min-w-0">
      {cleanup && canBegin && (
        <div className="space-y-2">
          <div className="hub-row">
            <SingleChoice
              title="分析范围"
              value={analysisMode}
              change={setAnalysisMode}
              options={[
                { value: "incremental", label: "增量分析" },
                { value: "full", label: "全量重新分析" },
              ]}
            />
            <TaskActions
              operation={{ ...request, full: analysisMode === "full" }}
              disabled={
                !latest ||
                (analysisMode === "full"
                  ? !props.cleanupTotal
                  : props.completed)
              }
            />
          </div>
          <p className="text-xs text-muted">
            {props.completed
              ? "当前没有待分析的会话。"
              : "增量仅处理新增、变化或未完成的会话。"}
            全量重做保留人工决定，不执行清理。
          </p>
        </div>
      )}
      {data?.answerDraft && (
        <section className="space-y-2">
          <b>待确认问答 · {data.answerDraft.title}</b>
          <p className="whitespace-pre-wrap">{data.answerDraft.body}</p>
          {data.answerDraft.evidence?.map((ref, i) => (
            <div className="hub-row" key={i}>
              依据 {i + 1} · 第 {ref.line} 行{" "}
              <Source id={ref.id} line={ref.line} />
            </div>
          ))}
          <button
            className="act"
            disabled={decide.isPending}
            onClick={() =>
              decide.mutate({
                action: "answer_decision",
                ticket: data.ticket,
                accept: true,
              })
            }
          >
            存入待验证知识
          </button>
          <button
            className="act"
            disabled={decide.isPending}
            onClick={() =>
              decide.mutate({
                action: "answer_decision",
                ticket: data.ticket,
                accept: false,
              })
            }
          >
            放弃草稿
          </button>
          {decide.error && <p role="alert">{decide.error.message}</p>}
        </section>
      )}
      {canDraft &&
        !active &&
        !data?.answerDraft &&
        state !== "paused" &&
        state !== "stale" && (
          <button
            type="button"
            className="act"
            aria-pressed={draft}
            onClick={() => setDraft(!draft)}
          >
            {draft
              ? "已允许回传脱敏问答草稿（随任务过期）"
              : "允许 AI 回传带依据的问答草稿"}
          </button>
        )}
      {kind === "ask" &&
        !data?.answerDraft &&
        (active || state === "paused" || state === "stale" ? (
          <p className="wrap-anywhere">本次问题 · {data?.question}</p>
        ) : (
          <textarea
            className="field w-full my-2"
            maxLength={1000}
            aria-label="知识库问题"
            placeholder="上次活动有哪些经验可以复用？"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
        ))}
      <div className="hub-row empty:hidden">
        {/* 提问入口已有范围标题，避免在问题下方重复显示任务名。 */}
        {!props.progressInParent && kind !== "ask" && <b>{labels[kind]}</b>}
        {state === "expired" && (
          <details className="text-xs text-muted">
            <summary className="cursor-pointer">任务已过期</summary>
            <time>{data?.at}</time>
          </details>
        )}
        {!cleanup && canBegin && !data?.answerDraft && !props.completed && (
          <TaskActions
            operation={request}
            disabled={!latest || (kind === "ask" && !question.trim())}
          />
        )}
      </div>
      {state && ["paused", "cancelled", "stale"].includes(state) && (
        <div role="status" className="space-y-2 text-sm">
          <div className="flex gap-3 flex-wrap">
            <b>
              {state === "paused"
                ? "已暂停"
                : state === "cancelled"
                  ? "已取消"
                  : "状态待确认"}
            </b>
            <time className="text-muted">{data?.at}</time>
          </div>
          {state === "stale" && (
            <p>
              超过 5 分钟未收到进展，AI 可能已暂停或结束。收到回执后会自动更新。
            </p>
          )}
          {(state === "paused" || state === "stale") && (
            <a className="underline" href="/workspace/jobs">
              {state === "paused" ? "前往任务中心恢复" : "前往任务中心管理"}
            </a>
          )}
        </div>
      )}
      {review && !cleanup && !props.documents && canBegin && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">全量{operation}选项</summary>
          <p className="my-2">
            将重新评估{kind === "selection" ? "所选会话" : "全部会话"}
            ，仅覆盖已有{operation}结果。在任务中心领取后执行。
          </p>
          <TaskActions
            operation={{ ...request, full: true }}
            disabled={!latest}
          />
        </details>
      )}
      {needsRetry && (
        <a className="underline text-accent" href="/workspace/jobs">
          有 {data?.failedCount} 条失败，前往任务中心继续处理
        </a>
      )}

      {data && active && (
        <>
          {cleanup && (
            <div className="space-y-2 border-t border-line pt-2">
              <b className="text-sm">
                当前任务 ·{" "}
                {data.retry
                  ? "失败项重试"
                  : data.recheck
                    ? "复核"
                    : data.limited
                      ? "指定范围"
                      : data.full
                        ? "重新全量分析"
                        : "增量分析"}
              </b>
              <p className="text-xs text-muted">
                已保存 {data.processed ?? data.done ?? 0} · 失败{" "}
                {data.failedCount ?? 0} · 剩余 {data.remaining ?? "—"}
              </p>
              {(state === "running" || data.total !== undefined) && (
                <TaskProgress
                  label={state === "running" ? "AI 处理中" : "本次任务进度"}
                  awaitingCounts
                  at={data.at}
                  done={data.done}
                  total={data.total}
                />
              )}
            </div>
          )}
          {state === "waiting" && (
            <p className="text-muted">
              {review &&
                (data.retry
                  ? "仅重试已登记的失败项。"
                  : data.recheck
                    ? "仅重新核对本次锁定的复核会话。"
                    : data.limited
                      ? "仅处理本次锁定范围。"
                      : data.full
                        ? `全量${operation}，仅覆盖该任务的原结果。`
                        : `增量${operation}，跳过已完成版本。`)}
              任务有效期 24 小时。
            </p>
          )}
          {state === "waiting" && data.queueId && (
            <TaskActions
              operation={{ action: "deliver_task", ids: [data.queueId] }}
            />
          )}
          {state === "running" && !props.progressInParent && (
            <TaskProgress
              label="AI 处理中"
              awaitingCounts
              at={data.at}
              done={data.done}
              total={data.total}
            />
          )}
        </>
      )}
      {data && (state === "done" || state === "failed") && (
        <div className="space-y-2 text-sm">
          <div className="flex items-center gap-2">
            {state === "failed" ? (
              <CircleAlert size={16} className="text-critical" />
            ) : (
              <CircleCheck size={16} className="text-accent" />
            )}
            <b>{state === "failed" ? "已结束 · 未完成" : "AI 已完成"}</b>
            <time className="ml-auto text-xs text-muted">{data.at}</time>
          </div>
          {state === "done" && !props.progressInParent && (
            <TaskProgress compact finished label={labels[kind] + "已完成"} />
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="text-critical">
          {cleanup && error instanceof TypeError
            ? "无法连接 Archive Desk，请检查网页服务后重试。"
            : error.message}
        </p>
      )}
      {cleanup && error && (
        <button
          type="button"
          className="act"
          disabled={isFetching}
          onClick={() => void refetch()}
        >
          重新读取任务
        </button>
      )}
    </div>
  );
}
