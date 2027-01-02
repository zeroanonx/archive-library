"use client";
import { TaskActions } from "@/components/task-actions";
import { ProjectLabel } from "@/components/ui/project-label";
import {
  useFilteredList,
  sourceLabel,
} from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { AnalysisPanel } from "@/components/workspace/analysis-panel";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Management } from "@/components/management/management";
import { CleanupBatches, useCleanupHistory } from "./batches";
import { Plan } from "./plan";
import { sessionTitle } from "@/utils";
import { read } from "@/api";
import type { Session } from "@/type";
import { projectName } from "@/utils";
import { useAction, useDashboard } from "@/hooks";
import { Source } from "@/components/workspace/controls";

/** @function 分别审核段落和整条会话，已生成的整条清理建议可集中核对
 * @return 分析覆盖率、人工复核和清理预览、批次及结果列表
 */
export default function Cleanup() {
  const history = useCleanupHistory();
  const [browsing, browse] = useState(false);
  const [tab, setTab] = useState("全部结果");
  const [preview, setPreview] = useState<string>();
  const all = tab !== "待复核" && tab !== "建议清理";
  const choice = useAction();

  const [targets, setTargets] = useState<Session[]>([]);
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const candidates = useQuery({
    queryKey: ["cleanup", false],
    queryFn: ({ signal }) => read("cleanup", { all: "0" }, signal),
  });
  const results = useQuery({
    queryKey: ["cleanup", true],
    queryFn: ({ signal }) => read("cleanup", { all: "1" }, signal),
  });
  const { error, isFetching } = all ? results : candidates;
  const index = useAction();
  const dashboard = useDashboard().data;
  /** @computed 清单只统计仍可执行的建议，保护记录仍可在全部结果追溯 */
  const pending = candidates.data?.rows ?? [];
  const review = pending.filter((r) => r.scope === "review");
  const suggested = pending.filter((r) => r.scope !== "review");
  /** @computed 每个段落方案按一条会话计入建议清理 */
  const partial = suggested.filter((r) => r.scope === "partial").length;
  const analyzed = results.data?.rows ?? [];
  const keep = analyzed.filter(
    (r) => r.review?.decision === "保留" && !r.review.plan
  );
  /** @computed 待处理队列排除已保护、已决策项，全部结果保留原分析 */
  const rows =
    tab === "待复核"
      ? review
      : tab === "建议清理"
        ? suggested
        : tab === "建议保留"
          ? keep
          : tab === "已处理"
            ? analyzed.filter((r) => r.choice || r.decision)
            : analyzed;
  /** @computed 旧版记录没有分析时间，跳过空值 */
  const last = analyzed
    .map((r) => r.review?.analyzedAt ?? "")
    .sort()
    .at(-1);
  const snapshot = candidates.isSuccess ? candidates.data.snapshot : undefined;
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
    projects: library.data,
    fields: {
      人工判断: (r) =>
        r.choice === "never"
          ? "永久保护"
          : r.choice === "keep"
            ? "本版保留"
            : r.choice === "mistake"
              ? "本版误判"
              : "未标记",
      线索: (r) => r.flags,
      客户端: sourceLabel,
      清理建议: (r) =>
        r.review?.plan ? "段落清理" : r.review?.decision || "未分析",
    },
  });
  const visible = list.matched;
  /** @function 进入指定队列时清空旧筛选，避免预览范围被局部过滤
   * @param name 当前结果分类
   */
  function selectTab(name: string) {
    setTab(name);
    list.reset();
  }
  const tabs = (
    <div className="hub-tabs" aria-label="清理视图">
      <button aria-pressed={!browsing} onClick={() => browse(false)}>
        分析与清理
      </button>
      <button aria-pressed={browsing} onClick={() => browse(true)}>
        批次记录 {history.data?.rows.length}
      </button>
    </div>
  );
  if (browsing)
    return (
      <>
        {tabs}
        <CleanupBatches query={history} />
      </>
    );
  return (
    <>
      {tabs}
      <AnalysisPanel
        kind="cleanup"
        cleanup={{
          suggestionCount: snapshot ? suggested.length : undefined,
          reviewCount: snapshot ? review.length : undefined,
          keepCount: results.isSuccess ? keep.length : undefined,
          last,
        }}
      />
      <div className="grid gap-3 md:grid-cols-2">
        <section className="analysis-panel">
          <h2>待复核 · {snapshot ? review.length : "—"}</h2>
          <p className="text-sm text-muted">
            在任务中心可选择一次汇总确认，或全权委托 AI
            处理剩余项。证据不足时跳过。
          </p>
          <div className="hub-row">
            <button className="act" onClick={() => selectTab("待复核")}>
              查看复核清单
            </button>
            <TaskActions
              disabled={
                !snapshot ||
                !review.length ||
                choice.isPending ||
                candidates.isFetching
              }
              operation={{
                action: "cleanup_begin",
                kind: "review",
                snapshot,
              }}
            />
          </div>
        </section>
        <section className="analysis-panel">
          <h2>建议清理 · {snapshot ? suggested.length : "—"}</h2>
          <p className="text-sm text-muted">
            整条回收 {suggested.length - partial} 条 · 部分清理 {partial}{" "}
            条。段落仅在阅读版隐藏。
          </p>
          <div className="hub-row">
            <button className="act" onClick={() => selectTab("建议清理")}>
              查看清理清单
            </button>
            <button
              className="act primary"
              disabled={
                !snapshot ||
                !suggested.length ||
                choice.isPending ||
                candidates.isFetching
              }
              onClick={() => {
                selectTab("建议清理");
                setPreview(snapshot);
              }}
            >
              预览 AI 清理任务
            </button>
          </div>
        </section>
      </div>
      {preview && (
        <section className="hub-card space-y-2">
          <h2>确认全库清理范围</h2>
          {preview !== snapshot ? (
            <p role="alert">建议已变化，请重新预览。</p>
          ) : (
            <>
              <p>
                共 {suggested.length}{" "}
                条，不受下方筛选影响。整条移入回收站并暂停同步，部分清理保留原文、搜索和导出。在任务中心领取后
                AI 将直接执行，可按批次撤销。
              </p>
              <div className="max-h-60 overflow-auto divide-y divide-line">
                {suggested.map((r) => (
                  <div className="py-2 text-sm wrap-anywhere" key={r.id}>
                    <b>
                      {r.scope === "partial" ? "部分清理" : "整条回收"} ·{" "}
                      {r.alias || r.aiTitle || sessionTitle(r.title)}
                    </b>{" "}
                    <Source id={r.id} />
                    <p>{r.review?.reason}</p>
                    {r.review?.paragraphs?.map((h) => (
                      <p key={h.line + "-" + h.part}>
                        第 {h.line} 行第 {h.part} 段 · {h.reason}
                      </p>
                    ))}
                    {r.review?.retain && <p>保留 · {r.review.retain}</p>}
                  </div>
                ))}
              </div>
              <TaskActions
                disabled={choice.isPending || candidates.isFetching}
                operation={{
                  action: "cleanup_begin",
                  kind: "execute",
                  snapshot: preview,
                }}
                onSuccess={() => setPreview(undefined)}
              />
            </>
          )}
          <button className="act" onClick={() => setPreview(undefined)}>
            取消预览
          </button>
        </section>
      )}

      {tab === "已处理" && (
        <p className="text-xs text-muted">
          这里列出在库会话的人工决定。整条回收记录可在批次详情或回收站查看。
        </p>
      )}
      <div className="hub-tabs">
        {["全部结果", "待复核", "建议清理", "建议保留", "已处理"].map(
          (name) => (
            <button
              key={name}
              aria-pressed={tab === name}
              onClick={() => selectTab(name)}
            >
              {name}
            </button>
          )
        )}
      </div>
      {candidates.error && all && (
        <p role="alert">{candidates.error.message}</p>
      )}
      {choice.error && <p role="alert">{choice.error.message}</p>}
      <details className="workspace-options">
        <summary>
          {all
            ? "误判与永久保护规则"
            : "请先核对原文，优先移入回收站 · 筛选规则"}
        </summary>
        <p className="text-muted">
          {all
            ? "已决定的段落方案可在此撤销。误判仅保护当前版本，永久保护跨版本生效，可随时解除。人工判断不会改写原分析。"
            : "候选仅供核对。重复提问可能有不同答案，失败记录也可能有排查价值。收藏、置顶、改名和含补丁的会话不参与筛选。"}
        </p>
      </details>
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
          <div className="hub-list">
            {list.page.map((row) => (
              <div className="review-entry" key={row.id}>
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex items-start gap-2">
                    <h2 className="flex-1">
                      {row.alias || row.aiTitle || sessionTitle(row.title)}
                    </h2>
                    <Source id={row.id} />
                  </div>
                  <div className="hub-row text-xs text-muted empty:hidden">
                    {row.review && (
                      <>
                        <strong className="text-accent">
                          {row.review.decision === "复核"
                            ? "待人工复核"
                            : row.review.plan
                              ? "保留会话 · 清理段落"
                              : row.review.decision === "建议清理"
                                ? "建议整条清理"
                                : row.review.decision}
                        </strong>
                        <span>
                          置信度 {row.review.confidence}% · {row.review.engine}
                        </span>
                      </>
                    )}
                    {row.flags.map((flag) => (
                      <span className="hub-pill" key={flag}>
                        {flag}
                      </span>
                    ))}
                  </div>
                  {row.review && <p>{row.review.reason}</p>}
                  {row.review?.retain && <p>保留 · {row.review.retain}</p>}
                  {row.review?.duplicateOf && (
                    <div className="hub-row">
                      关联保留会话 <Source id={row.review.duplicateOf} />
                    </div>
                  )}
                  {row.decision ? (
                    <Plan
                      key={row.decision[0]}
                      row={row}
                      plan={row.decision[0]}
                      decided={row.decision[1]}
                    />
                  ) : (
                    !all &&
                    (row.review?.plan ? (
                      <Plan
                        key={row.review.plan}
                        row={row}
                        plan={row.review.plan}
                      />
                    ) : (
                      <button className="act" onClick={() => setTargets([row])}>
                        处理整条会话
                      </button>
                    ))
                  )}
                  <div className="entry-meta">
                    <ProjectLabel path={row.project} library={library.data} />
                    <span>{sourceLabel(row)}</span>
                    <time>{row.archived?.slice(0, 10)}</time>
                  </div>
                  <div className="hub-row text-xs">
                    {row.choice && (
                      <span>
                        {row.choice === "never"
                          ? "永久保护"
                          : row.choice === "keep"
                            ? "本版保留"
                            : "本版误判"}
                      </span>
                    )}
                    {(row.choice
                      ? ["clear"]
                      : ["keep", "mistake", "never"]
                    ).map((value) => (
                      <button
                        key={value}
                        className="hub-action"
                        disabled={choice.isPending}
                        onClick={() =>
                          choice.mutate({
                            action: "cleanup_choice",
                            id: row.id,
                            signature: row.signature,
                            value,
                          })
                        }
                      >
                        {value === "clear"
                          ? "解除标记"
                          : value === "never"
                            ? "永不建议清理"
                            : value === "keep"
                              ? "保留本版"
                              : "标记误判"}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>
          {list.pager}
        </>
      ) : (
        <p className="hub-empty">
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
        />
      )}
    </>
  );
}
