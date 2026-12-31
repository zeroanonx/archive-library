"use client";
import { ProjectLabel } from "@/components/ui/project-label";
import {
  useFilteredList,
  sourceLabel,
  ListSelection,
} from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { AnalysisPanel } from "@/components/workspace/analysis-panel";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Management } from "@/components/management/management";
import { Tick } from "@/components/ui/controls";
import { clientOf, sessionTitle } from "@/utils";
import { read } from "@/api";
import type { Session } from "@/type";
import { projectName } from "@/utils";
import { useAction, useDashboard } from "@/hooks";
import { Source } from "@/components/workspace/controls";

/** @function 仅勾选当前筛查范围，提交时固定会话版本，复用会话管理的预检与确认
 * @return 只展示清理线索，查看原文和删除均须用户主动操作
 */
export default function Cleanup() {
  const [all, setAll] = useState(false);
  const choice = useAction();
  const [selected, setSelected] = useState<string[]>([]);
  const [targets, setTargets] = useState<Session[]>([]);
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const { data, error, isFetching } = useQuery({
    queryKey: ["cleanup", all],
    queryFn: ({ signal }) => read("cleanup", { all: all ? "1" : "0" }, signal),
  });
  const index = useAction();
  const dashboard = useDashboard().data;
  const rows = data?.rows || [];
  const list = useFilteredList(rows, {
    placeholder: "搜索会话、项目或清理理由",
    text: (r) => [
      r.title,
      r.alias,
      r.aiTitle,
      r.id,
      r.review?.reason,
      r.project,
      projectName(r.project, library.data?.names),
      library.data?.chineseNames?.[r.project || ""],
    ],
    fields: {
      人工判断: (r) =>
        r.choice === "never"
          ? "永久保护"
          : r.choice === "mistake"
            ? "本版误判"
            : "未标记",
      线索: (r) => r.flags,
      客户端: sourceLabel,
      清理建议: (r) => r.review?.decision || "未分析",
    },
    onFilter: () => setSelected([]),
  });
  const visible = list.matched;
  const ids = new Set(selected);
  const chosen = visible.filter((row) => ids.has(row.id));
  return (
    <>
      <AnalysisPanel kind="cleanup" />
      <div className="hub-row">
        {["清理候选", "全部分析结果"].map((name, i) => (
          <button
            key={name}
            className="hub-pill"
            aria-pressed={all === !!i}
            onClick={() => {
              setAll(!!i);
              setSelected([]);
              list.reset();
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {choice.error && <p role="alert">{choice.error.message}</p>}
      {all ? (
        <p className="text-muted">
          全部结果仅供查看与纠错。误判仅保护当前版本，永久保护跨版本生效，可随时解除。人工判断不会改写原分析。
        </p>
      ) : (
        <p className="text-muted">
          这些是待核对的线索。重复提问可能有不同答案，失败记录也可能有排查价值。请先查看原文，优先移入回收站。收藏、置顶、改名和含补丁的会话不参与筛选。
        </p>
      )}
      {dashboard && dashboard.indexed < dashboard.sessions && (
        <div className="hub-row">
          还有 {dashboard.sessions - dashboard.indexed} 条会话未建立索引。
          <button
            className="act"
            disabled={index.isPending}
            onClick={() => index.mutate({ action: "reindex" })}
          >
            {index.isPending ? "整理中…" : "更新索引"}
          </button>
          {index.error && <p role="alert">{index.error.message}</p>}
        </div>
      )}
      {error && <p role="alert">{error.message}</p>}
      {list.controls}
      {visible.length > 0 ? (
        <>
          {!all && (
            <div className="hub-row sticky top-0 py-3 bg-surface border-b border-line">
              <ListSelection
                page={list.page}
                matched={visible}
                selected={selected}
                change={setSelected}
              />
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
          )}
          <div className="hub-list">
            {list.page.map((row) => (
              <div className="hub-row" key={row.id}>
                {!all && (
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
                )}
                <div className="flex-1 min-w-0">
                  <b>{row.alias || row.aiTitle || sessionTitle(row.title)}</b>
                  <div className="hub-row text-xs my-2">
                    {row.choice && (
                      <span>
                        {row.choice === "never" ? "永久保护" : "本版误判"}
                      </span>
                    )}
                    {(row.choice ? ["clear"] : ["mistake", "never"]).map(
                      (value) => (
                        <button
                          key={value}
                          className="underline"
                          disabled={choice.isPending}
                          onClick={() =>
                            choice.mutate(
                              {
                                action: "cleanup_choice",
                                id: row.id,
                                signature: row.signature,
                                value,
                              },
                              {
                                onSuccess: () =>
                                  setSelected((ids) =>
                                    ids.filter((id) => id !== row.id)
                                  ),
                              }
                            )
                          }
                        >
                          {value === "clear"
                            ? "解除标记"
                            : value === "never"
                              ? "永不建议清理"
                              : "标记误判"}
                        </button>
                      )
                    )}
                  </div>
                  {row.review && (
                    <p>
                      {row.review.decision} · 置信度 {row.review.confidence}% ·{" "}
                      {row.review.engine}
                      <br />
                      {row.review.reason}
                    </p>
                  )}
                  <p className="text-xs text-muted">
                    <ProjectLabel path={row.project} library={library.data} /> ·{" "}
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
          {list.pager}
        </>
      ) : (
        <p>
          {isFetching ? (
            <TaskProgress label="正在读取清理建议" />
          ) : list.active ? (
            "没有符合筛选条件的会话。"
          ) : all ? (
            "暂无分析结果。"
          ) : (
            "暂无需要进一步确认或建议清理的会话。"
          )}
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
