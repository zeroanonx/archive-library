"use client";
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

/** @function 按原始项目标识展示和筛选项目，名称编辑由每行独立管理
 * @return 支持原始路径和自定义名称查找的项目表单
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
  const items = list.page;
  return (
    <>
      <p className="text-muted">
        输入后自动保存。中文名称可用于 AI
        检索。显示名称留空恢复原短名，两个字段均不改变来源路径。
      </p>
      <details className="hub-card">
        <summary>AI 建议项目名称与跨来源关联</summary>
        <HostTask kind="projects" />
        <HostTask kind="links" />
      </details>
      {list.controls}
      {query.error && <p role="alert">{query.error.message}</p>}
      {!items?.length && (
        <p className="hub-empty">
          {query.isPending ? (
            <TaskProgress label="正在读取项目" />
          ) : (
            "没有匹配项目"
          )}
        </p>
      )}
      <div className="hub-list">
        {items?.map(({ path, n }) => (
          <div key={path}>
            <div className="grid gap-3 items-center sm:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
              <div className="min-w-0 sm:col-span-2 xl:col-span-1">
                <div className="flex items-center gap-3 text-sm font-semibold">
                  <ProjectLabel path={path} library={query.data} />
                  <span className="ml-auto shrink-0 rounded-md bg-soft px-2 py-1 text-xs font-normal tabular-nums text-muted">
                    {n} 条
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted">{path || "无路径"}</p>
              </div>
              {path && <ProjectNames path={path} library={query.data} />}
            </div>
            {path && <ProjectSpace path={path} total={n} />}
          </div>
        ))}
      </div>
      {list.pager}
    </>
  );
}

type Names = { chineseName: string; name: string };

/** @function 每行独立保留输入草稿，停止输入 500 毫秒或失焦时提交两个名称
 * @param props 项目原路径和最近一次读取的名称映射
 * @return 自动保存的名称输入框和本行保存状态
 */
function ProjectNames({ path, library }: { path: string; library?: Library }) {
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

  return (
    <>
      {(["chineseName", "name"] as const).map((field) => {
        const label = field === "chineseName" ? "中文名称" : "显示名称";
        return (
          <label key={field} className="grid min-w-0 gap-1 text-xs text-muted">
            {label}
            <input
              className="field w-full text-ink bg-soft border-transparent hover:border-line focus:bg-surface"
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
                if (e.key === "Enter" && !e.nativeEvent.isComposing) flush();
              }}
            />
          </label>
        );
      })}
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
    </>
  );
}
