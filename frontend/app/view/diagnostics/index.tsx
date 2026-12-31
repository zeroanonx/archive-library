"use client";
import { useFilteredList } from "@/components/workspace/list-filters";
import Metrics from "@/view/metrics";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";

import { useMutation } from "@tanstack/react-query";
import { ShieldCheck, ScanSearch } from "lucide-react";
import { read } from "@/api";
import { Source } from "@/components/workspace/controls";

/** @function 仅用户触发时扫描本机，凭据结果只列类型与位置
 * @return 可过滤的检查结果，检查本身不更改记录
 */
export default function Diagnostics() {
  const scan = useMutation({
    mutationFn: ({
      route,
      full = false,
    }: {
      route: "health" | "sensitive";
      full?: boolean;
    }) => read(route, { full: full ? "1" : "0" }, new AbortController().signal),
    onMutate: () => {
      list.reset();
    },
    retry: false,
  });
  const data = scan.data;
  const list = useFilteredList(data?.rows || [], {
    placeholder: "搜索问题、原因或会话 ID",
    text: (r) => [r.reason, r.id, r.kind],
    fields: { 问题类型: (r) => r.kind },
  });
  return (
    <>
      <div className="hub-card">
        <HostTask kind="audit" />
      </div>
      <p className="text-muted">
        默认增量检查，复用已检查版本的结果。来源状态和本地图片路径会重新核实。
      </p>
      <div className="hub-card divide-y divide-line">
        {(
          [
            [
              "health",
              ScanSearch,
              "归档完整性",
              "检查索引、来源、空会话、重复内容和失效图片。不会自动删除记录。",
              "检查知识库",
            ],
            [
              "sensitive",
              ShieldCheck,
              "敏感信息",
              "仅检查本机文本中的密码、访问令牌和私钥，可能漏报或误报。",
              "检查敏感信息",
            ],
          ] as const
        ).map(([route, Icon, title, description, label]) => (
          <section key={route} className="space-y-3 pb-4 last:pb-0">
            <div className="hub-row">
              <h2 className="flex items-center gap-2 mr-auto">
                <Icon size={17} />
                {title}
              </h2>
              <div className="flex gap-2">
                <button
                  className="act primary"
                  disabled={scan.isPending}
                  onClick={() => scan.mutate({ route })}
                >
                  {label}
                </button>
                <button
                  className="act"
                  disabled={scan.isPending}
                  onClick={() => scan.mutate({ route, full: true })}
                >
                  全量重查
                </button>
              </div>
            </div>
            <p className="text-muted">{description}</p>
            <HostTask kind={route} />
          </section>
        ))}
      </div>
      {scan.isPending && <TaskProgress label="正在检查知识库" />}
      {scan.error && <p role="alert">{scan.error.message}</p>}
      {data && (
        <section className="hub-card">
          <h2>
            {scan.variables?.route === "health" ? "归档完整性" : "敏感信息"} ·{" "}
            {data.total} 条线索
          </h2>
          <p className="text-muted">
            本次检查 {data.checked} 项 · 复用 {data.reused}{" "}
            项，以下包含既有线索。
          </p>
          {!!data.skipped && <p>已跳过 {data.skipped} 张外部图片。</p>}
          {data.total > 0 && list.controls}
          {list.active && !list.matched.length && <p>暂无匹配结果</p>}
          <div className="hub-list">
            {list.page.map((r, i) => (
              <div key={i} className="hub-row">
                <div className="flex-1">
                  <b>{r.kind}</b>　{r.reason}
                  <p className="text-muted text-xs">{r.id}</p>
                </div>
                {r.id && r.kind !== "孤立记录" && <Source id={r.id} />}
              </div>
            ))}
          </div>
          {list.pager}
        </section>
      )}
      <Metrics />
    </>
  );
}
