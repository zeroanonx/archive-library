"use client";
import { AnalysisPanel } from "@/components/workspace/analysis-panel";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Management } from "@/components/management/management";
import { Tick } from "@/components/ui/controls";
import { clientOf, sessionTitle } from "@/utils";
import { read } from "@/api";
import type { Session } from "@/type";
import { projectName } from "@/utils";
import { useDashboard } from "@/hooks";
import { Source } from "@/components/workspace/controls";

/** @function 仅勾选当前筛查范围，提交时固定会话版本，复用会话管理的预检与确认
 * @return 只展示清理线索，查看原文和删除均须用户主动操作
 */
export default function Cleanup() {
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [targets, setTargets] = useState<Session[]>([]);
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const { data, error, isFetching } = useQuery({
    queryKey: ["cleanup"],
    queryFn: ({ signal }) => read("cleanup", {}, signal),
  });
  const dashboard = useDashboard().data;
  const rows = data?.rows || [];
  const flags = [...new Set(rows.flatMap((row) => row.flags))];
  const visible = filter
    ? rows.filter((row) => row.flags.includes(filter))
    : rows;
  const ids = new Set(selected);
  const chosen = visible.filter((row) => ids.has(row.id));
  return (
    <>
      <AnalysisPanel kind="cleanup" />
      <p className="text-muted">
        这些是待核对的线索。重复提问可能有不同答案，失败记录也可能有排查价值。请先查看原文，优先移入回收站。收藏、置顶、改名和含补丁的会话不参与筛选。
      </p>
      {dashboard && dashboard.indexed < dashboard.sessions && (
        <p>还有未整理的会话，请先到知识中心更新索引。</p>
      )}
      {error && <p role="alert">{error.message}</p>}
      <div className="hub-row">
        {["", ...flags].map((flag) => (
          <button
            key={flag}
            className={"act " + (flag === filter ? "primary" : "")}
            onClick={() => {
              setFilter(flag);
              setSelected([]);
            }}
          >
            {flag || "全部线索"}
          </button>
        ))}
      </div>
      {visible.length > 0 ? (
        <>
          <div className="hub-row sticky top-0 py-3 bg-surface border-b border-line">
            <button
              className="act"
              onClick={() =>
                setSelected(
                  chosen.length === visible.length
                    ? []
                    : visible.map((r) => r.id)
                )
              }
            >
              {chosen.length === visible.length ? "取消全选" : "全选"}
            </button>
            <span className="text-muted flex-1">
              已选 {chosen.length} / {visible.length}
            </span>
            <button
              disabled={!chosen.length}
              className="act primary"
              onClick={() => setTargets(chosen)}
            >
              处理所选
            </button>
          </div>
          <div className="hub-list">
            {visible.map((row) => (
              <div className="hub-row" key={row.id}>
                <Tick
                  name={sessionTitle(row.title)}
                  checked={ids.has(row.id)}
                  change={(next) =>
                    setSelected(
                      next
                        ? [...selected, row.id]
                        : selected.filter((id) => id !== row.id)
                    )
                  }
                />
                <div className="flex-1 min-w-0">
                  <b>{sessionTitle(row.title)}</b>
                  {row.review && (
                    <p>
                      {row.review.decision} · 置信度 {row.review.confidence}% ·{" "}
                      {row.review.engine}
                      <br />
                      {row.review.reason}
                    </p>
                  )}
                  <p className="text-xs text-muted">
                    {projectName(row.project, library.data?.names)} ·{" "}
                    {clientOf(row.id)} · {row.archived?.slice(0, 10)}
                  </p>
                  <div className="hub-row">
                    {row.flags.map((flag) => (
                      <span className="hub-pill" key={flag}>
                        {flag}
                      </span>
                    ))}
                  </div>
                </div>
                <Source id={row.id} />
              </div>
            ))}
          </div>
        </>
      ) : (
        <p>
          {isFetching
            ? "正在读取…"
            : "暂无 AI 建议复核或清理的会话。保留理由可在知识中心查看。"}
        </p>
      )}
      {targets.length > 0 && (
        <Management
          panel="actions"
          rows={targets}
          library={library.data}
          close={() => setTargets([])}
          clear={() => setSelected([])}
        />
      )}
    </>
  );
}
