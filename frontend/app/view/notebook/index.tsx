"use client";
import { useFilteredList } from "@/components/workspace/list-filters";
import { Suspense, useState } from "react";
import Organize from "@/view/organize";
import { usePathname, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { useAction } from "@/hooks";
import type { Card } from "@/type";
import { HostTask } from "@/components/host-task";
import { Relations } from "./relations";
import { ProjectLabel } from "@/components/ui/project-label";
import { Options } from "@/components/workspace/options";
import { Source } from "@/components/workspace/controls";
import { TaskProgress } from "@/components/ui/task-progress";
/** @constant 提供常用条目及专用关联类型，其他名称可直接输入 */
const kinds = [
  "专题",
  "任务",
  "个人偏好",
  "长期记忆",
  "图片文字",
  "逻辑项目",
  "分类",
  "标签",
];
const states = [
  "未完成",
  "已完成",
  "已暂停",
  "当前有效",
  "待验证",
  "已废弃",
  "已被替代",
  "存在冲突",
  "仅供参考",
  "已停用",
];
/** @function 从查询参数接收全局检索选中的证据
 * @return 专题与分类共享页，切换时保留未保存的编辑内容
 */
export default function Notebook() {
  const path = usePathname();
  const [organizing, setOrganizing] = useState(path === "/workspace/organize");
  return (
    <>
      <div className="flex gap-6 border-b border-line">
        {["专题条目", "分类与标签"].map((title, i) => (
          <button
            key={title}
            aria-pressed={organizing === !!i}
            className="border-b-2 border-transparent pb-3 text-sm text-muted aria-pressed:border-accent aria-pressed:text-accent aria-pressed:font-semibold"
            onClick={() => setOrganizing(!!i)}
          >
            {title}
          </button>
        ))}
      </div>
      <div hidden={organizing} className="space-y-4">
        <Suspense>
          <Editor />
        </Suspense>
      </div>
      {organizing && <Organize />}
    </>
  );
}
/** @function 保存用户核实的知识和逻辑项目，编辑携带版本号防止覆盖新内容
 * @return 可按类型、状态和关键字过滤的知识列表
 */
function Editor() {
  const params = useSearchParams();
  const cards = useQuery({
    queryKey: ["cards"],
    queryFn: ({ signal }) => read("cards", {}, signal),
  });
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const initial = params.get("kind");
  const list = useFilteredList(cards.data?.rows || [], {
    placeholder: "搜索类型、标题、别名或项目",
    initial: initial ? { 知识类型: [initial] } : {},
    text: (c) => [
      c.kind,
      c.title,
      c.body,
      ...c.aliases,
      ...c.paths,
      ...c.paths.map((path) => library.data?.chineseNames?.[path]),
    ],
    fields: { 知识类型: (c) => c.kind, 状态: (c) => c.status },
  });
  const kind = list.filters["知识类型"]?.[0];
  const rows = list.matched;
  const fresh: Card = {
    kind: kind || "专题",
    status: "待验证",
    title: "",
    body: "",
    aliases: [],
    paths: [],
    ids: params.get("ids")?.split("\n") || [],
  };
  const [draft, setDraft] = useState<Card | null>(
    params.has("ids") ? fresh : null
  );
  const job = useAction();
  return (
    <>
      <details className="hub-card">
        <summary>AI 跨会话整理</summary>
        <p className="text-muted">
          汇总重复内容、梳理前后变化并核对长期偏好。建议只在 AI
          对话中展示，确认后才保存。
        </p>
        <HostTask kind="synthesis" />
        <HostTask kind="remember" />
      </details>
      {list.controls}
      <div className="hub-row">
        <button
          disabled={!!draft}
          className="act primary"
          onClick={() => setDraft(fresh)}
        >
          新建条目
        </button>
      </div>
      {(job.isPending || cards.isLoading || library.isLoading) && (
        <TaskProgress label={job.isPending ? "正在保存" : "正在读取知识"} />
      )}
      {(job.error || cards.error || library.error) && (
        <p role="alert">
          {(job.error || cards.error || library.error)?.message}
        </p>
      )}

      {draft && (
        <form
          key={draft.key || "new"}
          className="hub-card"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            const ids = String(form.get("ids")).split(/\s+/).filter(Boolean);
            const card = {
              ...draft,
              kind: draft.kind.trim(),
              title: String(form.get("title")).trim(),
              body: String(form.get("body")).trim(),
              aliases: String(form.get("aliases"))
                .split(/[,，]/)
                .map((t) => t.trim())
                .filter(Boolean),
              ids,
              // 解除关联时同步移除对应的证据，其他引用保持原版本。
              evidence: draft.evidence?.filter((ref) => ids.includes(ref.id)),
              timeline: undefined,
              updated: undefined,
            };
            job.mutate(
              { action: "save_card", card },
              {
                onSuccess: () => {
                  list.update("", { 知识类型: [card.kind] });
                  setDraft(null);
                },
              }
            );
          }}
        >
          <div className="hub-row">
            <b>
              {draft.key ? "编辑" : "新建"} · {draft.kind}
            </b>
            <span className="text-muted text-xs">
              仅「当前有效」的项目与别名参与范围匹配
            </span>
          </div>
          {!draft.key && (
            <label className="hub-row">
              类型
              <input
                className="field flex-1 min-w-0"
                required
                list="card-kinds"
                placeholder="输入类型或选择已有类型"
                value={draft.kind}
                onChange={(e) => setDraft({ ...draft, kind: e.target.value })}
              />
              <datalist id="card-kinds">
                {[
                  ...new Set([
                    ...kinds,
                    ...(cards.data?.rows.map((c) => c.kind) || []),
                  ]),
                ].map((k) => (
                  <option key={k} value={k} />
                ))}
              </datalist>
            </label>
          )}
          <input
            required
            name="title"
            autoFocus
            className="field w-full"
            placeholder="名称"
            defaultValue={draft.title}
          />
          <textarea
            className="field w-full min-h-28"
            name="body"
            placeholder="记录值得保留的内容、依据和后续变化"
            defaultValue={draft.body}
          />
          <input
            name="aliases"
            className="field w-full"
            placeholder="别名，以逗号分隔"
            defaultValue={draft.aliases.join(", ")}
          />
          <Options
            title="关联路径"
            projects={library.data}
            multiple
            options={
              library.data?.projects.map((p) => p.path).filter(Boolean) || []
            }
            value={draft.paths}
            change={(paths) => setDraft({ ...draft, paths })}
          />
          <textarea
            name="ids"
            className="field w-full min-h-16"
            placeholder="证据会话 ID，每行一个"
            defaultValue={draft.ids.join("\n")}
          />
          <Options
            title="条目状态"
            options={states}
            value={[draft.status]}
            change={(v) => setDraft({ ...draft, status: v[0] || draft.status })}
          />
          <div className="hub-row">
            <button disabled={job.isPending} className="act primary">
              保存条目
            </button>
            <button
              type="button"
              className="act"
              onClick={() => setDraft(null)}
            >
              取消
            </button>
          </div>
        </form>
      )}
      {!rows.length && !draft && (
        <p className="text-muted">
          暂无匹配条目。可以在全局检索中勾选多条会话建立专题，再核实证据和有效性。
        </p>
      )}
      {rows.length > 0 && <Relations library={library.data} rows={rows} />}
      <div className="hub-list">
        {list.page.map((c) => (
          <div key={c.key} className="space-y-3">
            <div className="hub-row">
              <b>{c.title}</b>
              <span className="hub-pill">
                {c.kind} · {c.status}
              </span>
              {c.updated && (
                <time className="text-xs text-muted" dateTime={c.updated}>
                  更新于 {new Date(c.updated).toLocaleString()}
                </time>
              )}
              <button
                className="ml-auto text-accent"
                disabled={!!draft}
                onClick={() => {
                  setDraft(c);
                  document.querySelector(".hub-content")?.scrollTo(0, 0);
                }}
              >
                编辑
              </button>
            </div>
            <p className="whitespace-pre-wrap">{c.body}</p>
            <p className="text-xs text-muted">
              {c.aliases.join(" · ")}
              {c.paths.map((path) => (
                <span key={path} className="block mt-2">
                  <ProjectLabel path={path} library={library.data} />
                  <span className="block">{path}</span>
                </span>
              ))}
            </p>
            {c.kind === "逻辑项目" && c.status === "当前有效" && (
              <a
                className="text-accent underline"
                href={
                  "/workspace/explore?" +
                  new URLSearchParams({ project: c.title, timeline: "1" })
                }
              >
                项目时间线
              </a>
            )}
            {!!c.timeline?.length && (
              <details>
                <summary>证据时间线 · {c.timeline.length}</summary>
                {c.timeline.map((ref, i) => (
                  <div key={i} className="hub-row text-xs mt-2">
                    <span>{ref.time || "时间未知"}</span>
                    <span className="wrap-anywhere">{ref.id}</span>
                    {ref.stale ? (
                      <span>来源已变化，请重新核实</span>
                    ) : (
                      <Source
                        id={ref.id}
                        line={ref.line}
                        label={`第 ${ref.line} 行`}
                      />
                    )}
                  </div>
                ))}
              </details>
            )}
            {c.ids
              .filter((id) => !c.timeline?.some((ref) => ref.id === id))
              .map((id) => (
                <div className="hub-row text-xs" key={id}>
                  {id}
                  <Source id={id} />
                </div>
              ))}
          </div>
        ))}
      </div>
      {list.pager}
    </>
  );
}
