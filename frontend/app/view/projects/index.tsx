"use client";
import { ArrowLeft, Folder, Pencil, Check } from "lucide-react";
import { ProjectSpace } from "./space";
import { ProjectLabel } from "@/components/ui/project-label";
import { useFilteredList } from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { manage, read } from "@/api";
import { projectName } from "@/utils";
import type { Library } from "@/type";

/** @function 按原始项目标识展示和筛选项目，打开详情时保留目录筛选与页码
 * @return 项目目录或选中项目的知识空间
 */
export default function Projects() {
  const query = useQuery({
    refetchOnWindowFocus: "always",
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const list = useFilteredList(query.data?.projects || [], {
    placeholder: "搜索中文名称、项目或完整路径",
    text: (p) => [
      p.path,
      projectName(p.path, query.data?.names),
      query.data?.chineseNames?.[p.path],
    ],
    fields: {
      中文名: (p) => (query.data?.chineseNames?.[p.path] ? "已设置" : "未设置"),
      显示名: (p) => (query.data?.names?.[p.path] ? "已自定义" : "默认名称"),
    },
  });
  const [selected, select] = useState<string>();
  const current = query.data?.projects.find((p) => p.path === selected);
  if (current)
    return (
      <>
        <div className="hub-row">
          <button className="act" autoFocus onClick={() => select(undefined)}>
            <ArrowLeft size={15} />
            项目目录
          </button>
          <h2 className="min-w-0 truncate">
            <ProjectLabel
              path={current.path}
              library={query.data}
              layout="inline"
            />
          </h2>
        </div>
        <p className="text-xs text-muted">{current.path}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <ProjectNames path={current.path} library={query.data} />
          <span className="col-span-full text-xs text-muted">
            自动保存 · 中文名称可用于 AI 检索，显示名称留空恢复原名。
          </span>
        </div>
        <ProjectSpace path={current.path} total={current.n} />
      </>
    );
  return (
    <>
      <details className="hub-card">
        <summary>AI 建议项目名称与跨来源关联</summary>
        <HostTask kind="projects" />
        <HostTask kind="links" />
      </details>
      {list.controls}
      {query.error && <p role="alert">{query.error.message}</p>}
      {!list.page.length && (
        <p className="hub-empty">
          {query.isPending ? (
            <TaskProgress label="正在读取项目" />
          ) : (
            "没有匹配项目"
          )}
        </p>
      )}
      {!!list.page.length && (
        <div className="record-list">
          <table aria-label="项目目录">
            <thead>
              <tr>
                <th className="w-[30%]">项目名称</th>
                <th>来源路径</th>
                <th className="w-20">会话数</th>
                <th className="w-28 text-right">操作</th>
              </tr>
            </thead>
            <tbody>
              {list.page.map(({ path, n }) => (
                <tr key={path}>
                  <td>
                    <div className="flex min-w-0 items-center gap-2 font-medium">
                      <Folder size={18} className="shrink-0 text-muted" />
                      {path ? (
                        <ProjectNames path={path} library={query.data} inline />
                      ) : (
                        <ProjectLabel path={path} library={query.data} />
                      )}
                    </div>
                  </td>
                  <td className="record-path" title={path}>
                    {path || "无路径"}
                  </td>
                  <td className="tabular-nums">{n} 条</td>
                  <td>
                    {path && (
                      <button
                        className="record-open after:hidden"
                        onClick={() => select(path)}
                      >
                        知识空间
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {list.pager}
    </>
  );
}

type Names = { chineseName: string; name: string };

/** @function 按项目路径独立保留列表或详情的输入草稿，停止输入 500 毫秒或失焦时提交两个名称
 * @param props 项目原路径、最近一次读取的名称映射和行内模式标记
 * @return 自动保存的名称输入框和本行保存状态
 */
function ProjectNames({
  path,
  library,
  inline,
}: {
  path: string;
  library?: Library;
  inline?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const client = useQueryClient();
  const [draft, setDraft] = useState<Names | null>(null);
  const values = draft ?? {
    chineseName: library?.chineseNames?.[path] ?? "",
    name: library?.names?.[path] ?? "",
  };
  const timer = useRef<number | null>(null);
  const composing = useRef(false);
  const job = useMutation({
    // 本机管理接口共用写锁，快速换行时也按输入顺序提交。
    scope: { id: "project-name" },
    mutationFn: (names: Names) =>
      manage({
        action: "project-name",
        project: path,
        name: names.name.trim(),
        chineseName: names.chineseName.trim(),
      }),
    onSuccess: async (_, saved) => {
      await client.invalidateQueries({ queryKey: ["library"] });
      // 旧请求完成时保留后续输入，避免刷新打断编辑。
      setDraft((current) => (current === saved ? null : current));
    },
  });
  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    []
  );

  /** @function 合并连续输入，输入法组词期间只更新草稿
   * @param input 当前项目正在编辑的字段
   */
  function edit(input: HTMLInputElement) {
    const next = { ...values, [input.name]: input.value };
    setDraft(next);
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    if (composing.current) return;
    timer.current = window.setTimeout(() => {
      timer.current = null;
      job.mutate(next);
    }, 500);
  }

  /** @function 失焦或回车时立即提交尚未发送的草稿，失败后允许再次提交 */
  function flush() {
    if (!draft || composing.current || (timer.current === null && !job.isError))
      return;
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    job.mutate(draft);
  }

  // 保存失败时保持输入框和草稿，允许在原行重试。
  if (inline && !editing && !job.isError && !draft)
    return (
      <button
        type="button"
        className="group flex items-center min-w-0 gap-2 text-left hover:text-accent"
        aria-label={"编辑项目名称 " + path}
        title="编辑项目名称"
        onClick={() => setEditing(true)}
      >
        <ProjectLabel path={path} library={library} />
        <Pencil
          size={13}
          className="shrink-0 text-muted group-hover:text-accent"
          aria-hidden="true"
        />
      </button>
    );
  const fields: (keyof Names)[] = inline
    ? ["name", "chineseName"]
    : ["chineseName", "name"];
  return (
    <div
      className={
        inline ? "min-w-0 flex-1 grid gap-1.5 font-normal" : "contents"
      }
    >
      {fields.map((field) => {
        const label = field === "chineseName" ? "中文名称" : "显示名称";
        return (
          <label
            key={field}
            className={
              inline
                ? "flex items-center gap-2 text-xs text-muted whitespace-nowrap"
                : "grid min-w-0 gap-1 text-xs text-muted"
            }
          >
            {label}
            <input
              className="field w-full text-ink bg-soft border-transparent hover:border-line focus:bg-surface"
              autoFocus={inline && field === "name"}
              aria-label={label + " " + path}
              name={field}
              maxLength={60}
              value={values[field]}
              placeholder={
                field === "chineseName" ? "未设置" : projectName(path)
              }
              onChange={(e) => edit(e.currentTarget)}
              onCompositionStart={() => {
                composing.current = true;
                if (timer.current !== null) window.clearTimeout(timer.current);
                timer.current = null;
              }}
              onCompositionEnd={(e) => {
                composing.current = false;
                edit(e.currentTarget);
              }}
              onBlur={flush}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                  flush();
                  if (inline) setEditing(false);
                }
              }}
            />
          </label>
        );
      })}
      {inline && (
        <button
          type="button"
          className="inline-flex gap-1 items-center justify-self-end text-xs text-accent min-h-6 hover:underline"
          onClick={() => setEditing(false)}
        >
          <Check size={14} />
          完成
        </button>
      )}
      {job.isPending && (
        <span role="status" className="col-span-full text-xs text-muted">
          正在保存项目名称
        </span>
      )}
      {job.error && (
        <p role="alert" className="col-span-full">
          {job.error.message}，请按回车重试。
        </p>
      )}
    </div>
  );
}
