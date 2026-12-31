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
      <details className="hub-card">
        <summary className="cursor-pointer">高级工具 · 检索评估</summary>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            const lines = String(new FormData(e.currentTarget).get("cases"))
              .trim()
              .split("\n")
              .map((s) => s.trim().split(/\s+/, 2));
            if (JSON.stringify(lines) === JSON.stringify(cases))
              void test.refetch();
            else setCases(lines);
          }}
        >
          <p className="text-muted">
            每行输入一个不含空格的检索词和期望会话
            ID，用空格分隔。按默认排序检查前十条。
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
                {test.data.length}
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
