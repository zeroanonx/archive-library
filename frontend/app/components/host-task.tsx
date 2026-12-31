"use client";
import { useToast } from "@/components/ui/toast";
import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { TaskProgress } from "@/components/ui/task-progress";
import { CircleAlert, CircleCheck, Copy } from "lucide-react";
import { manage, read } from "@/api";
import type { Session } from "@/type";

/** @enum 与完整 MCP 的 archive_feedback.kind 对应，区分同一库的并行任务 */
export const labels = {
  topic: "整理需求专题",
  memory: "核对规则与偏好",
  taxonomy: "建议分类与标签",
  ocr: "识别归档图片文字",
  selection: "评估所选会话",
  cleanup: "深度清理评估",
  knowledge: "整理知识",
  clients: "发现客户端",
  health: "诊断知识库",
  sensitive: "评估敏感信息风险",
  duplicates: "复核重复归档与图片",
  sync: "诊断同步异常",
  projects: "建议项目名称",
  weekly: "生成周报",
  candidates: "评估待收录会话",
};

/** @function 请求与当前库绑定的提示词，跟踪宿主回执并刷新受影响的列表。离开页面由查询库停止轮询
 * @param props 任务种类，决定提示词与刷新范围
 * @return 可复制的完整指令及本机最近一次回传的纯文本报告
 */
export function HostTask(props: {
  kind: keyof typeof labels;
  completed?: boolean;
  /** 外层已展示复核进度时，仅显示任务状态与本次计数。 */
  progressInParent?: boolean;
  rows?: Pick<Session, "id" | "signature">[];
}) {
  const { kind } = props;
  const notify = useToast();
  const client = useQueryClient();
  const {
    data: latest,
    error,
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
  // 只在当前选择与原任务版本一致时展示报告，切换选择不复用旧报告。
  const rows = props.rows?.map(({ id, signature }) => ({ id, signature }));
  const data =
    props.rows && JSON.stringify(rows) !== JSON.stringify(latest?.rows)
      ? undefined
      : latest;
  const begin = useMutation({
    mutationFn: (full: boolean) =>
      manage({ action: "host_begin", kind, rows, full }),
    retry: false,
    onSuccess: async () => {
      await refetch();
    },
  });
  const state = error ? undefined : data?.state;
  const active = state === "waiting" || state === "running";
  useEffect(() => {
    if (state === "running" && (kind === "knowledge" || kind === "cleanup")) {
      void client.invalidateQueries({ queryKey: ["review-status"] });
      return;
    }
    if (!state || state === "idle" || state === "waiting") return;
    const keys =
      kind === "projects"
        ? ["library"]
        : kind === "clients"
          ? ["clients", "library"]
          : kind === "cleanup" || kind === "knowledge" || kind === "selection"
            ? ["review-status", "cleanup", "dashboard", "insights"]
            : [];
    for (const key of keys) void client.invalidateQueries({ queryKey: [key] });
  }, [state, kind, client]);
  const review =
    kind === "selection" || kind === "knowledge" || kind === "cleanup";
  return (
    <div className="space-y-3 min-w-0">
      <div className="flex gap-3 items-center flex-wrap">
        <b>{labels[kind]}</b>
        {!error &&
          !active &&
          state !== "paused" &&
          state !== "stale" &&
          !props.completed && (
            <button
              type="button"
              className="act ml-auto"
              disabled={!latest || begin.isPending}
              onClick={() => begin.mutate(false)}
            >
              {data?.report ? "生成新指令" : "交给 AI"}
            </button>
          )}
      </div>
      {state && ["paused", "cancelled", "stale", "expired"].includes(state) && (
        <div role="status" className="space-y-2 text-sm">
          <div className="flex gap-3 flex-wrap">
            <b>
              {state === "paused"
                ? "已暂停"
                : state === "cancelled"
                  ? "已取消"
                  : state === "expired"
                    ? "指令已过期"
                    : "状态待确认"}
            </b>
            <time className="text-muted">{data?.at}</time>
          </div>
          {state === "stale" ? (
            <p>
              超过 5 分钟未收到进展，AI 可能已暂停或结束。收到回执后会自动更新。
            </p>
          ) : (
            data?.report && (
              <p className="whitespace-pre-wrap wrap-anywhere">{data.report}</p>
            )
          )}
          {(state === "paused" || state === "stale") && (
            <a className="underline" href="/workspace/jobs">
              {state === "paused" ? "前往任务中心恢复" : "前往任务中心管理"}
            </a>
          )}
        </div>
      )}
      {review &&
        !error &&
        !active &&
        state !== "paused" &&
        state !== "stale" && (
          <details className="text-xs text-muted">
            <summary className="cursor-pointer">全量复核选项</summary>
            <p className="my-2">
              将重新评估{kind === "selection" ? "所选会话" : "全部会话"}
              ，逐条覆盖已有 AI 摘要和复核结论。仅生成指令，发送给 AI
              后才会执行。
            </p>
            <button
              type="button"
              className="act danger"
              disabled={!latest || begin.isPending}
              onClick={() => begin.mutate(true)}
            >
              生成全量复核指令
            </button>
          </details>
        )}
      {begin.isPending && <TaskProgress label="正在生成指令" />}
      {data && active && (
        <>
          {state === "waiting" && (
            <p className="text-muted">
              {review &&
                (data.full
                  ? "全量复核，将覆盖原结果。"
                  : "增量复核，跳过已完成版本。")}
              复制指令，发给已连接 Archive Desk 完整 MCP 的
              AI。网页会自动刷新结果。指令 24
              小时内有效，云端模型可能接收数据并计费。
            </p>
          )}
          {state === "running" && (
            <div className="space-y-2">
              {props.progressInParent ? (
                <div
                  role="status"
                  className="flex flex-wrap items-center gap-3 text-xs tabular-nums"
                >
                  <span className="font-medium">AI 处理中</span>
                  {data.full && data.total !== undefined && (
                    <span>
                      本次全量复核 {data.done} / {data.total}
                    </span>
                  )}
                  <time className="ml-auto text-muted">{data.at}</time>
                </div>
              ) : (
                <TaskProgress
                  label="AI 处理中"
                  awaitingCounts
                  at={data.at}
                  done={data.done}
                  total={data.total}
                />
              )}
              {data.report && (
                <p className="text-sm text-muted whitespace-pre-wrap wrap-anywhere">
                  {data.report === "开始核对"
                    ? "正在核对，结果会自动刷新"
                    : data.report}
                </p>
              )}
            </div>
          )}
          <details>
            <summary className="cursor-pointer text-muted">
              查看完整指令
            </summary>
            <textarea
              className="field w-full min-h-36"
              aria-label={labels[kind] + "指令"}
              readOnly
              value={data.prompt}
            />
          </details>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              className={state === "running" ? "act" : "act primary"}
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(data.prompt);
                  notify(
                    state === "running" ? "已复制" : "已复制，请发送给 AI"
                  );
                } catch {
                  notify("复制失败，请展开「查看完整指令」手动复制", "error");
                }
              }}
            >
              <Copy size={15} />
              复制指令
            </button>
            {state === "waiting" && (
              <span className="text-xs text-muted">等待 AI 接收</span>
            )}
          </div>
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
            <b>
              {state === "failed"
                ? "已结束 · 未完成"
                : props.progressInParent
                  ? "AI 已完成"
                  : "AI 报告"}
            </b>
            <time className="ml-auto text-xs text-muted">{data.at}</time>
          </div>
          {state === "done" && !props.progressInParent && (
            <TaskProgress compact finished label={labels[kind] + "已完成"} />
          )}
          <p className="whitespace-pre-wrap wrap-anywhere">{data.report}</p>
        </div>
      )}
      {(begin.error || error) && (
        <p role="alert" className="text-critical">
          {(begin.error || error)?.message}
        </p>
      )}
    </div>
  );
}
