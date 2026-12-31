"use client";
import { HostTask } from "@/components/host-task";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ShieldCheck, ScanSearch } from "lucide-react";
import { read } from "@/api";
import { Source } from "@/components/workspace/controls";

/** @function 仅用户触发时扫描本机，凭据结果只列类型与位置
 * @return 可过滤的检查结果，检查本身不更改记录
 */
export default function Diagnostics() {
  const [kind, setKind] = useState("");
  const scan = useMutation({
    mutationFn: ({
      route,
      full = false,
    }: {
      route: "health" | "sensitive";
      full?: boolean;
    }) => read(route, { full: full ? "1" : "0" }, new AbortController().signal),
    onMutate: () => setKind(""),
    retry: false,
  });
  const data = scan.data;
  return (
    <>
      <p className="text-muted">
        默认增量检查，复用已检查版本的结果。来源状态和本地图片路径会重新核实。
      </p>
      <div className="grid md:grid-cols-2 gap-4">
        <section className="hub-card">
          <ScanSearch />
          <h2>归档完整性</h2>
          <p className="text-muted">
            检查索引、来源状态、空会话、重复内容和失效图片。不会自动删除记录。
          </p>
          <HostTask kind="health" />
          <button
            className="act"
            disabled={scan.isPending}
            onClick={() => scan.mutate({ route: "health" })}
          >
            检查知识库
          </button>
          <button
            className="ml-3 text-muted hover:text-accent"
            disabled={scan.isPending}
            onClick={() => scan.mutate({ route: "health", full: true })}
          >
            全量重查
          </button>
        </section>
        <section className="hub-card">
          <ShieldCheck />
          <h2>敏感信息</h2>
          <p className="text-muted">
            定位常见密码、访问令牌与私钥。仅检查本机文本，可能漏报或误报。
          </p>
          <HostTask kind="sensitive" />
          <button
            className="act"
            disabled={scan.isPending}
            onClick={() => scan.mutate({ route: "sensitive" })}
          >
            检查敏感信息
          </button>
          <button
            className="ml-3 text-muted hover:text-accent"
            disabled={scan.isPending}
            onClick={() => scan.mutate({ route: "sensitive", full: true })}
          >
            全量重查
          </button>
        </section>
      </div>
      {scan.isPending && <p role="status">正在检查，请稍候…</p>}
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
          {data.total > 0 && (
            <div className="hub-row">
              {Object.entries(data.counts).map(([name, n]) => (
                <button
                  key={name}
                  className="act"
                  aria-pressed={kind === name}
                  onClick={() => setKind(name === kind ? "" : name)}
                >
                  {kind === name ? "✓ " : ""}
                  {name} {n}
                </button>
              ))}
            </div>
          )}
          <div className="hub-list">
            {data.rows
              .filter((r) => !kind || r.kind === kind)
              .map((r, i) => (
                <div key={i} className="hub-row">
                  <div className="flex-1">
                    <b>{r.kind}</b>　{r.reason}
                    <p className="text-muted text-xs">{r.id}</p>
                  </div>
                  {r.id && r.kind !== "孤立记录" && <Source id={r.id} />}
                </div>
              ))}
          </div>
        </section>
      )}
    </>
  );
}
