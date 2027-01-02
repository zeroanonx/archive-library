"use client";
import { useState } from "react";
import { SingleChoice } from "@/components/workspace/options";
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
  const [mode, setMode] = useState("incremental");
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
      <div className="hub-row">
        <SingleChoice
          title="检查范围"
          value={mode}
          change={setMode}
          options={[
            { value: "incremental", label: "增量检查" },
            { value: "full", label: "全量重查" },
          ]}
        />
        <span className="text-xs text-muted">
          {mode === "full" ? "重新检查全部版本。" : "复用已检查版本的结果。"}
          来源状态和本地图片路径会重新核实。
        </span>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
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
          <section key={route} className="hub-card flex flex-col">
            <div className="space-y-2">
              <div className="hub-row justify-between">
                <h2 className="flex items-center gap-2">
                  <Icon size={17} />
                  {title}
                </h2>
                <button
                  className="act"
                  disabled={scan.isPending}
                  onClick={() => scan.mutate({ route, full: mode === "full" })}
                >
                  {mode === "full" ? "全量重查" : label}
                </button>
              </div>
              <p className="text-muted">{description}</p>
            </div>
            <div className="border-t border-line pt-3 mt-auto">
              <HostTask kind={route} />
            </div>
          </section>
        ))}
      </div>
      {scan.isPending && (
        <TaskProgress
          label={
            scan.variables?.route === "sensitive"
              ? "正在检查敏感信息"
              : "正在检查知识库"
          }
        />
      )}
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
          {list.active && !list.matched.length && (
            <p className="hub-empty">暂无匹配结果</p>
          )}
          <div className="hub-list">
            {list.page.map((r, i) => (
              <div key={i} className="hub-row">
                <div className="flex-1">
                  <b>{r.kind}</b>　{r.reason}
                  <p className="text-muted text-xs">{r.id}</p>
                </div>
                {r.id && r.kind !== "孤立记录" && (
                  <Source id={r.id} line={r.line} />
                )}
              </div>
            ))}
          </div>
          {list.pager}
        </section>
      )}
      <section className="hub-card">
        <h2>知识质量</h2>
        <HostTask kind="audit" />
      </section>
      <Metrics />
    </>
  );
}
