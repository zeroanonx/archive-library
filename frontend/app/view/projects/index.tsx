"use client";
import { ProjectLabel } from "@/components/ui/project-label";
import { useFilteredList } from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";

import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { projectName } from "@/utils";
import { useAction } from "@/hooks";

/** @function 按原始项目标识保存展示名，空值恢复推断的短名
 * @return 支持原始路径和自定义名称查找的项目表单
 */
export default function Projects() {
  const query = useQuery({
    refetchOnWindowFocus: "always",
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const job = useAction();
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
        中文名称可用于 AI
        检索。显示名称留空恢复原短名，两个字段均不改变来源路径。
      </p>
      <section className="hub-card">
        <HostTask kind="projects" />
      </section>
      {list.controls}
      {job.isPending && <TaskProgress label="正在保存项目名称" />}
      {query.error && <p role="alert">{query.error.message}</p>}
      {!items?.length && (
        <p>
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
            <form
              className="grid gap-3 items-center sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto]"
              onSubmit={(e) => {
                e.preventDefault();
                const form = new FormData(e.currentTarget);
                job.mutate({
                  action: "project-name",
                  project: path,
                  name: String(form.get("name") || "").trim(),
                  chineseName: String(form.get("chineseName") || "").trim(),
                });
              }}
            >
              <div className="min-w-0 sm:col-span-3 xl:col-span-1">
                <div className="flex items-center gap-2 font-semibold">
                  <ProjectLabel path={path} library={query.data} />
                  <span className="shrink-0 rounded-md bg-soft px-2 py-1 text-xs font-normal tabular-nums text-muted">
                    {n} 条
                  </span>
                </div>
                <p className="text-xs text-muted">{path || "无路径"}</p>
              </div>
              {path && (
                <>
                  <label className="grid min-w-0 gap-1 text-xs text-muted">
                    中文名称
                    <input
                      className="field w-full text-ink"
                      aria-label={"中文名称 " + path}
                      name="chineseName"
                      maxLength={60}
                      key={query.data?.chineseNames?.[path] || ""}
                      defaultValue={query.data?.chineseNames?.[path]}
                      placeholder="未设置"
                    />
                  </label>
                  <label className="grid min-w-0 gap-1 text-xs text-muted">
                    显示名称
                    <input
                      className="field w-full text-ink"
                      aria-label={"显示名称 " + path}
                      name="name"
                      maxLength={60}
                      defaultValue={query.data?.names?.[path]}
                      placeholder={projectName(path)}
                    />
                  </label>
                  <button className="act self-end" disabled={job.isPending}>
                    保存
                  </button>
                </>
              )}
            </form>
            {job.variables?.project === path && job.error && (
              <p role="alert">{job.error.message}</p>
            )}
          </div>
        ))}
      </div>
      {list.pager}
    </>
  );
}
