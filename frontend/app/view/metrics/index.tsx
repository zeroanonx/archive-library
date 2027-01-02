"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { TaskProgress } from "@/components/ui/task-progress";
import { useAction } from "@/hooks";
/** @function 使用用户指定的检索词和期望会话评估前十条命中，不把样例上传或写进归档
 * @return 索引覆盖率和逐项评估结果
 */
export default function Metrics() {
  const job = useAction();
  const facets = useQuery({
    queryKey: ["facets"],
    queryFn: ({ signal }) => read("facets", {}, signal),
  });
  const cards = useQuery({
    queryKey: ["cards"],
    queryFn: ({ signal }) => read("cards", {}, signal),
  });
  const active =
    cards.data?.rows.filter(
      (c) => !["已停用", "已被替代", "已废弃"].includes(c.status)
    ) || [];
  const sourced = active.filter((c) => c.timeline?.length);
  const stale = sourced.filter((c) => c.timeline?.some((r) => r.stale));
  const f = facets.data;
  const [cases, setCases] = useState<string[][]>([]);
  const test = useQuery({
    queryKey: ["evaluation", cases],
    enabled: cases.length > 0,
    queryFn: async ({ signal }) => {
      const results = [];
      for (const [q, id] of cases) {
        const start = performance.now();
        const result = await read("explore", { q, limit: "10" }, signal);
        results.push({
          q,
          id,
          rank: result.rows.findIndex((row) => row.id === id) + 1,
          ms: Math.round(performance.now() - start),
        });
      }
      return results;
    },
  });
  return (
    <>
      <section id="index" className="hub-card">
        <div className="hub-row">
          <b>字段索引</b>
          <button
            disabled={job.isPending}
            className="act ml-auto"
            onClick={() => job.mutate({ action: "reindex" })}
          >
            更新索引
          </button>
        </div>
        {f && (
          <TaskProgress
            label="已索引会话"
            done={f.indexed}
            total={f.total || 1}
          />
        )}
        {(job.isPending || facets.isLoading) && (
          <TaskProgress label="正在更新索引" />
        )}

        <p className="text-muted">
          只处理缺失或有变化的记录。初次生成时会读取历史正文，不调用外部模型。
        </p>
      </section>
      <section className="hub-card">
        <h2>知识质量</h2>
        {cards.error && <p role="alert">{cards.error.message}</p>}
        {cards.isLoading && <TaskProgress label="正在核对来源" />}
        {cards.data && (
          <>
            <p>
              使用中的条目 {active.length} · 附行号证据 {sourced.length} ·
              来源变化 {stale.length} · 已过期{" "}
              {active.filter((c) => c.expired).length}
            </p>
            <p>
              待验证 {active.filter((c) => c.status === "待验证").length} ·
              存在冲突 {active.filter((c) => c.status === "存在冲突").length} ·
              已保存问答 {active.filter((c) => c.kind === "问答").length}
            </p>
            <p className="text-muted">
              同一条目可能同时需要多项复核。已停用、已被替代及已废弃的条目不计入。
            </p>
            <a className="act" href="/workspace/notebook?inbox=1">
              打开知识收件箱
            </a>
          </>
        )}
      </section>
      <details className="hub-card">
        <summary className="cursor-pointer">高级工具 · 检索评估</summary>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            const lines = String(new FormData(e.currentTarget).get("cases"))
              .trim()
              .split("\n")
              .map((s) => s.trim().split(/\s+(?=\S+$)/));
            if (JSON.stringify(lines) === JSON.stringify(cases))
              void test.refetch();
            else setCases(lines);
          }}
        >
          <p className="text-muted">
            每行输入检索词和期望会话 ID，用空格分隔。按默认排序检查前十条。
          </p>
          <textarea
            required
            name="cases"
            className="field w-full min-h-32"
            placeholder="支付修复 会话ID"
          />
          <button className="act primary" disabled={test.isFetching}>
            运行评估
          </button>
          {test.isFetching && <TaskProgress label="正在运行评估" />}
          {test.data && (
            <>
              <b className="ml-3">
                命中 {test.data.filter((t) => t.rank).length} /{" "}
                {test.data.length} · 首位命中{" "}
                {test.data.filter((t) => t.rank === 1).length} · 平均耗时{" "}
                {Math.round(
                  test.data.reduce((sum, t) => sum + t.ms, 0) / test.data.length
                )}{" "}
                ms
              </b>
              {test.data.map((t, i) => (
                <p key={i}>
                  {t.q} · {t.rank ? "第 " + t.rank + " 位" : "未命中"} · {t.ms}{" "}
                  ms
                </p>
              ))}
            </>
          )}
        </form>
      </details>
      {(test.error || job.error || facets.error) && (
        <p role="alert">{(test.error || job.error || facets.error)?.message}</p>
      )}
    </>
  );
}
