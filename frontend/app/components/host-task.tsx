"use client";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { manage, read } from "@/api";
import type { Session } from "@/type";

/** @enum 与完整 MCP 的 archive_feedback.kind 对应，区分同一库的并行任务 */
const labels = {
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
  rows?: Pick<Session, "id" | "signature">[];
}) {
  const { kind } = props;
  const [copy, setCopy] = useState("");
  const client = useQueryClient();
  const {
    data: latest,
    error,
    refetch,
  } = useQuery({
    queryKey: ["handoff", kind],
    queryFn: ({ signal }) => read("handoff", { kind }, signal),
    refetchInterval: (q) =>
      ["waiting", "running"].includes(q.state.data?.state ?? "") ? 3500 : false,
  });
  // 只在当前选择与原任务版本一致时展示报告，切换选择不复用旧报告。
  const rows = props.rows?.map(({ id, signature }) => ({ id, signature }));
  const data =
    kind === "selection" &&
    JSON.stringify(rows) !== JSON.stringify(latest?.rows)
      ? undefined
      : latest;
  const begin = useMutation({
    mutationFn: (full: boolean) =>
      manage({ action: "host_begin", kind, rows, full }),
    retry: false,
    onSuccess: async () => {
      setCopy("");
      await refetch();
    },
  });
  const state = data?.state;
  const active = state === "waiting" || state === "running";
  useEffect(() => {
    if (state === "running" && (kind === "knowledge" || kind === "cleanup")) {
      void client.invalidateQueries({ queryKey: ["review-status"] });
      return;
    }
    if (state !== "done" && state !== "failed") return;
    const keys =
      kind === "clients"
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
        {!active && !props.completed && (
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
      {review && !active && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">全量复核选项</summary>
          <p className="my-2">
            将重新评估{kind === "selection" ? "所选会话" : "全部会话"}
            ，逐条覆盖已有 AI 摘要和复核结论。仅生成指令，发送给 AI 后才会执行。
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
      {data && active && (
        <>
          <p className="text-muted">
            {review &&
              (data.full
                ? "全量复核，将覆盖原结果。"
                : "增量复核，跳过已完成版本。")}
            复制指令，发给已连接 Archive Desk 完整 MCP 的
            AI。网页会自动刷新结果。指令 24
            小时内有效，云端模型可能接收数据并计费。
          </p>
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
              className="act primary"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(data.prompt);
                  setCopy("已复制，请发送给 AI");
                } catch {
                  setCopy("展开「查看完整指令」手动复制");
                }
              }}
            >
              <Copy size={15} />
              复制指令
            </button>
            <span role="status">
              {state === "running" ? "AI 处理中" : copy || "等待 AI 接收"}
            </span>
          </div>
        </>
      )}
      {data?.report && (
        <div className="rounded-xl bg-soft p-3 text-sm">
          <b>
            {state === "failed"
              ? "任务未完成"
              : state === "done"
                ? "AI 报告"
                : "进度"}{" "}
            · {data.at}
          </b>
          <p className="whitespace-pre-wrap wrap-anywhere mt-2">
            {data.report}
          </p>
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
