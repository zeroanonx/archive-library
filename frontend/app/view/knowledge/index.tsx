"use client";
import { TaskActions } from "@/components/task-actions";
import { OrganizeAI } from "@/components/organize-ai";
import { ClientIcon } from "@/components/client-icon";
import { clientNames } from "@/constants";
import { ProjectLabel } from "@/components/ui/project-label";
import { Pagination } from "@/components/workspace/pagination";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";
import { AnalysisPanel } from "@/components/workspace/analysis-panel";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Options } from "@/components/workspace/options";
import { Search, RotateCcw } from "lucide-react";
import { read } from "@/api";
import { sessionTitle } from "@/utils";

import { useAction, useDashboard } from "@/hooks";
import { Source, Toggle } from "@/components/workspace/controls";

/** @function 按归档日期、知识类型和关键字查看摘要与可核实的证据
 * @return 分页知识清单与索引刷新入口
 */
export default function Knowledge() {
  const [project, setProject] = useState<string[]>([]);
  const [mode, setMode] = useState("all");
  const [filesOnly, showFiles] = useState(false);
  const [draft, setDraft] = useState("");
  const modes: Record<string, string> = {
    pending: "待提炼",
    facts: "会话要点",
    week: "近七天",
  };
  const [category, setCategory] = useState("");
  /** @function 分类与已提交的搜索条件组合，在服务端分页前精确匹配
   * @param value 再次点击当前分类会清除筛选
   */
  function selectCategory(value: string) {
    setCategory(value === category ? "" : value);
    setSkip(0);
  }
  const [q, setQ] = useState("");
  const [size, setSize] = useState(20);
  const [skip, setSkip] = useState(0);
  const dashboard = useDashboard().data;
  const index = useAction();
  const policy = useAction();
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const query = useQuery({
    queryKey: ["insights", mode, q, category, skip, size, filesOnly],
    enabled: !!dashboard?.indexed,
    queryFn: ({ signal }) =>
      read(
        "insights",
        {
          q,
          area: "public",
          source: filesOnly ? "documents" : "",
          category,
          skip: String(skip),
          limit: String(size),
          weekly: mode === "week" ? "1" : "0",
          pending: mode === "pending" ? "1" : "0",
          facts: mode === "facts" ? "1" : "0",
        },
        signal
      ),
  });
  const data = query.data;
  return (
    <>
      <OrganizeAI />
      {index.isPending && <TaskProgress compact label="正在整理索引" />}
      {policy.isPending && <TaskProgress label="正在保存设置" />}
      {index.error && <p role="alert">{index.error.message}</p>}
      {dashboard?.indexed === 0 && (
        <p className="hub-card">请先同步会话或点击「更新索引」生成摘录。</p>
      )}
      <div id="knowledge-task">
        <AnalysisPanel kind="knowledge" />
      </div>
      <details className="workspace-options" open={dashboard?.indexed === 0}>
        <summary>
          索引与提炼设置 · 已索引 {(dashboard?.indexed ?? 0).toLocaleString()}{" "}
          条
        </summary>
        <div className="hub-row">
          <p className="flex-1 text-muted">本机保留原文摘录</p>
          <button
            className="act"
            disabled={index.isPending}
            onClick={() => index.mutate({ action: "reindex" })}
          >
            {index.isPending ? "整理中…" : "更新索引"}
          </button>
        </div>
        <details className="hub-card">
          <summary>按项目或日期重新提炼</summary>
          <p className="text-muted">
            只处理以下范围内的会话，日期包含首尾。领取任务后将替换范围内的 AI
            知识，保留人工名称和分类。
          </p>
          <div className="hub-row">
            <div className="min-w-0 flex-1 basis-48">
              <Options
                title="提炼项目"
                projects={library.data}
                options={
                  library.data?.projects.map((p) => p.path).filter(Boolean) ||
                  []
                }
                value={project}
                change={setProject}
              />
            </div>
            <label>
              从{" "}
              <input
                type="date"
                value={start}
                onChange={(e) => setStart(e.target.value)}
                className="field"
              />
            </label>
            <label>
              至{" "}
              <input
                type="date"
                value={end}
                onChange={(e) => setEnd(e.target.value)}
                className="field"
              />
            </label>
            <TaskActions
              disabled={!project[0] && !start && !end}
              operation={{
                action: "host_begin",
                kind: "knowledge",
                full: true,
                scope: {
                  project: project[0] || undefined,
                  start: start || undefined,
                  end: end || undefined,
                },
              }}
            />
          </div>
          <p className="text-xs text-muted">至少选择一个项目或日期。</p>
        </details>

        {dashboard && (
          <details className="hub-card">
            <summary>
              AI 自动整理 · {dashboard.ai.enabled ? "已开启" : "未开启"} ·{" "}
              {dashboard.ai.pending.toLocaleString()} 条待提炼
            </summary>
            <p className="text-muted">
              开启后，用已加载 Archive Desk 技能的 AI 执行同步时，允许当前 AI
              读取尚未提炼的历史会话并写入摘要、标签和会话要点。可能消耗模型额度。网页和定时同步仅在本机摘录。
            </p>
            <fieldset disabled={policy.isPending}>
              <Toggle
                label="允许当前 AI 在同步后提炼待处理会话"
                value={dashboard.ai.enabled}
                change={(enabled) =>
                  policy.mutate({ action: "ai_policy", enabled })
                }
              />
            </fieldset>
            {policy.error && <p role="alert">{policy.error.message}</p>}
          </details>
        )}
      </details>

      {mode === "week" && <HostTask kind="weekly" />}
      <form
        className="list-filters knowledge-search"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(draft.trim());
          setSkip(0);
        }}
      >
        <label className="list-search">
          <Search size={15} />
          <input
            type="search"
            aria-label="检索知识"
            placeholder="项目、关键词或文件"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
        </label>
        <button
          type="button"
          className="act"
          aria-pressed={filesOnly}
          onClick={() => {
            showFiles(!filesOnly);
            setSkip(0);
          }}
        >
          {filesOnly ? "显示全部来源" : "仅上传文件"}
        </button>
        <Options
          title="知识范围"
          options={Object.values(modes)}
          value={mode === "all" ? [] : [modes[mode]]}
          change={(v) => {
            setMode(Object.keys(modes).find((k) => modes[k] === v[0]) || "all");
            setCategory("");
            setSkip(0);
          }}
        />
        <Options
          title="分类"
          options={(data?.stats["分类"] || []).map(([name]) => name)}
          counts={Object.fromEntries(data?.stats["分类"] || [])}
          value={category ? [category] : []}
          change={(v) => {
            setCategory(v[0] || "");
            setSkip(0);
          }}
        />
        <button className="act primary">搜索</button>
        <button
          type="button"
          className="act"
          onClick={() => {
            setMode("all");
            showFiles(false);
            setCategory("");
            setSkip(0);
            setDraft("");
            setQ("");
          }}
        >
          <RotateCcw />
          重置
        </button>
      </form>
      {query.error && <p role="alert">{query.error.message}</p>}
      {query.isFetching && <TaskProgress label="正在读取知识" />}
      {data && (
        <>
          {data.total === 0 && <p className="hub-empty">0 条</p>}
          {data.total > 0 && (
            <details className="workspace-options distribution">
              <summary>
                <span>
                  项目与客户端分布 ·{" "}
                  <span className="whitespace-nowrap">归档趋势</span>
                </span>
                <strong className="ml-auto shrink-0 tabular-nums">
                  {data.total.toLocaleString()} 条
                </strong>
              </summary>
              <div className="distribution-grid">
                {Object.entries(data.stats)
                  .filter(([name]) => name !== "分类")
                  .map(([name, items]) => {
                    // 归档日按日期倒序，条形比例以各组实际峰值为准。
                    const peak = Math.max(1, ...items.map(([, n]) => n));
                    return (
                      <section key={name} data-group={name}>
                        <h3>{name}</h3>
                        <dl>
                          {items.map(([key, n]) => (
                            <div key={key}>
                              <dt>
                                {name === "项目" ? (
                                  <ProjectLabel
                                    path={key}
                                    library={library.data}
                                  />
                                ) : name === "客户端" ? (
                                  <>
                                    <ClientIcon source={key} />
                                    <span
                                      className="truncate"
                                      title={clientNames.get(key) || key}
                                    >
                                      {clientNames.get(key) || key}
                                    </span>
                                  </>
                                ) : (
                                  key
                                )}
                              </dt>
                              <dd>
                                {n.toLocaleString()}
                                {name !== "项目" && (
                                  <svg
                                    width="100%"
                                    height="3"
                                    aria-hidden="true"
                                  >
                                    {/* 峰值悬殊时用起点标明非零项，条长仍按实际比例绘制。 */}
                                    {n > 0 && (
                                      <circle cx="1.5" cy="1.5" r="1.5" />
                                    )}
                                    <rect
                                      width={(n / peak) * 100 + "%"}
                                      height="3"
                                      rx="1.5"
                                    />
                                  </svg>
                                )}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </section>
                    );
                  })}
              </div>
            </details>
          )}
          {data.rows.map((r) => (
            <div className="hub-card knowledge-entry" key={r.id}>
              <h2 title={r.title || ""}>
                {r.alias || r.aiTitle || sessionTitle(r.title)}
              </h2>

              <div className="hub-row text-xs text-muted">
                <div className="entry-meta">
                  <ProjectLabel path={r.project} library={library.data} />
                  <span>{clientNames.get(r.source) || r.source}</span>
                  <time>{r.archived?.slice(0, 10)}</time>
                </div>
                <span>{r.ai ? "AI 提炼" : "本地摘录"}</span>
                <details>
                  <summary>{r.ai ? "重新提炼此条" : "提炼此条"}</summary>
                  <TaskActions
                    operation={{
                      action: "host_begin",
                      kind: "knowledge",
                      full: true,
                      scope: { id: r.id, signature: r.signature },
                    }}
                  />
                </details>
                <Source id={r.id} />
              </div>
              <p>{r.summary || "暂无提问"}</p>
              <div className="hub-row">
                <button
                  type="button"
                  className="hub-pill"
                  aria-pressed={category === r.category}
                  onClick={() => selectCategory(r.category)}
                >
                  {r.category}
                </button>
                {r.tags
                  .filter((t) => t !== r.category)
                  .map((t) => (
                    <a
                      className="hub-pill"
                      key={t}
                      href={
                        "/workspace/explore?" + new URLSearchParams({ tag: t })
                      }
                    >
                      {t}
                    </a>
                  ))}
              </div>
              {r.conclusion && (
                <p className="text-muted">
                  <b>{r.ai ? "结论" : "末次回复"}　</b>
                  {r.conclusion}
                </p>
              )}
              {!!r.files.length && (
                <p className="text-xs text-muted">{r.files.join(" · ")}</p>
              )}
              {!!r.facts.length && (
                <details open={mode === "facts"}>
                  <summary>
                    {r.factsTitle || r.category} · {r.facts.length}
                  </summary>
                  {Array.from(new Set(r.facts.map((f) => f.group))).map(
                    (group) => (
                      <div key={group ? "group:" + group : "ungrouped"}>
                        {group && <h3 className="mt-3 font-medium">{group}</h3>}
                        {r.facts
                          .filter((f) => f.group === group)
                          .map((f, i) => (
                            <p key={i} className="mt-2">
                              <b>{f.kind}</b> {f.text}{" "}
                              <span className="text-xs whitespace-nowrap">
                                <Source
                                  id={r.id}
                                  line={f.line}
                                  label={`第 ${f.line} 行`}
                                />
                              </span>
                            </p>
                          ))}
                      </div>
                    )
                  )}
                </details>
              )}
            </div>
          ))}
          <Pagination
            total={data.total}
            skip={skip}
            size={size}
            change={(next, n) => {
              setSize(n);
              setSkip(next);
            }}
          />
        </>
      )}
    </>
  );
}
