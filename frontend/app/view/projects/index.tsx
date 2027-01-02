"use client";
import {
  ArrowLeft,
  ChevronRight,
  Folder,
  FolderOpen,
  Pencil,
  Check,
} from "lucide-react";
import { ProjectSpace } from "./space";
import { ProjectLabel } from "@/components/ui/project-label";
import { useFilteredList } from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";

import { clientNames } from "@/constants";
import { Fragment, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { manage, read } from "@/api";
import { projectName } from "@/utils";
import type { Library } from "@/type";

/** *********************************** S 项目目录 **************************************** */
/** @function 展示客户端名称，未登记的导入来源沿用原标识
 * @param source 归档来源标识
 * @return 来源显示名
 */
function sourceName(source: string) {
  return source === "documents"
    ? "上传资料"
    : clientNames.get(source) || source;
}

/** @function 按项目分页，搜索所有来源路径，进入知识空间时保留展开状态
 * @return 项目目录或选中项目的知识空间
 */
export default function Projects() {
  const query = useQuery({
    refetchOnWindowFocus: "always",
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const list = useFilteredList(query.data?.projectGroups || [], {
    placeholder: "搜索项目、客户端或路径",
    text: ({ paths }) =>
      paths.flatMap(({ path, clients }) => [
        path,
        projectName(path, query.data?.names),
        query.data?.chineseNames?.[path],
        ...clients.flatMap(({ source }) => [source, sourceName(source)]),
      ]),
    fields: {
      中文名: ({ paths }) =>
        paths.map(({ path }) =>
          query.data?.chineseNames?.[path] ? "已设置" : "未设置"
        ),
      显示名: ({ paths }) =>
        paths.map(({ path }) =>
          query.data?.names?.[path] ? "已自定义" : "默认名称"
        ),
    },
  });
  /** @function 按稳定的主路径切换展开，筛选和分页后不串行
   * @param path 当前项目主路径
   */
  function toggle(path: string) {
    setExpanded((previous) => {
      const next = new Set(previous);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }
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
                <th className="w-[42%]">项目名称</th>
                <th>来源客户端</th>
                <th className="w-20">会话数</th>
                <th className="w-28 text-right">操作</th>
              </tr>
            </thead>
            <tbody>
              {list.page.map(({ path, n, paths }) => {
                const open = expanded.has(path);
                const clients = [
                  ...new Set(
                    paths.flatMap((item) =>
                      item.clients.map((client) => sourceName(client.source))
                    )
                  ),
                ];
                const Icon = open ? FolderOpen : Folder;
                return (
                  <Fragment key={path}>
                    <tr className={open ? "bg-soft/60" : undefined}>
                      <td>
                        <div className="flex min-w-0 items-center gap-2 font-medium">
                          <button
                            type="button"
                            className="inline-flex min-h-8 shrink-0 items-center gap-1 text-muted hover:text-accent"
                            aria-expanded={open}
                            aria-label={`${open ? "收起" : "展开"}来源 ${projectName(path, query.data?.names)}`}
                            onClick={() => toggle(path)}
                          >
                            <ChevronRight
                              size={14}
                              className={open ? "rotate-90" : undefined}
                            />
                            <Icon size={17} />
                          </button>
                          {path ? (
                            <ProjectNames
                              path={path}
                              library={query.data}
                              inline
                            />
                          ) : (
                            <ProjectLabel path={path} library={query.data} />
                          )}
                        </div>
                      </td>
                      <td className="text-muted">
                        <button
                          type="button"
                          className="block max-w-full truncate text-left hover:text-accent"
                          aria-expanded={open}
                          title={clients.join(" · ")}
                          onClick={() => toggle(path)}
                        >
                          {clients.join(" · ")}
                        </button>
                      </td>
                      <td className="tabular-nums whitespace-nowrap">{n} 条</td>
                      <td>
                        {paths.length > 1 ? (
                          <button
                            className="record-open after:hidden"
                            aria-expanded={open}
                            onClick={() => toggle(path)}
                          >
                            {open ? "收起" : paths.length + " 条路径"}
                          </button>
                        ) : (
                          path && (
                            <button
                              className="record-open after:hidden"
                              onClick={() => select(path)}
                            >
                              知识空间
                            </button>
                          )
                        )}
                      </td>
                    </tr>
                    {open &&
                      paths.map((item) => (
                        <tr key={item.path} className="bg-soft/25">
                          <td colSpan={2}>
                            <div className="pl-6 flex flex-col gap-1">
                              <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
                                {item.clients.map(({ source, n: count }) => (
                                  <span key={source}>
                                    {sourceName(source)}{" "}
                                    <span className="text-muted tabular-nums">
                                      {count} 条
                                    </span>
                                  </span>
                                ))}
                              </div>
                              <span className="text-muted text-xs select-text wrap-anywhere">
                                {item.path || "无路径"}
                              </span>
                            </div>
                          </td>
                          <td colSpan={2}>
                            {item.path && (
                              <button
                                className="record-open after:hidden text-xs"
                                onClick={() => select(item.path)}
                              >
                                知识空间
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {list.pager}
    </>
  );
}

/** *********************************** E 项目目录 **************************************** */

type Names = { chineseName: string; name: string };

/** *********************************** S 项目名称 **************************************** */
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
/** *********************************** E 项目名称 **************************************** */
