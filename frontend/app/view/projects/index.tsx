"use client";
import { HostTask } from "@/components/host-task";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { projectName } from "@/utils";
import { useAction } from "@/hooks";

/** @function 按原始项目标识保存展示名，空值恢复推断的短名
 * @return 支持原始路径和自定义名称查找的项目表单
 */
export default function Projects() {
  const [filter, setFilter] = useState("");
  const query = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const job = useAction();
  const items = query.data?.projects.filter((p) =>
    (p.path + " " + projectName(p.path, query.data?.names))
      .toLowerCase()
      .includes(filter.trim().toLowerCase())
  );
  return (
    <>
      <p className="text-muted">
        自定义名称只影响展示。留空保存即可恢复短名，来源路径保持不变。
      </p>
      <HostTask kind="projects" />
      <input
        className="field w-full"
        type="search"
        placeholder="搜索项目或完整路径"
        aria-label="查找项目"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />
      {query.error && <p role="alert">{query.error.message}</p>}
      {!items?.length && (
        <p>{query.isPending ? "正在读取…" : "没有匹配项目"}</p>
      )}
      <div className="hub-list">
        {items?.map(({ path, n }) => (
          <div key={path}>
            <form
              className="hub-row"
              onSubmit={(e) => {
                e.preventDefault();
                job.mutate({
                  action: "project-name",
                  project: path,
                  name: String(
                    new FormData(e.currentTarget).get("name") || ""
                  ).trim(),
                });
              }}
            >
              <div className="min-w-0 flex-1 basis-64">
                <b>{projectName(path, query.data?.names)}</b> · {n}
                <p className="text-xs text-muted">{path || "无路径"}</p>
              </div>
              {path && (
                <>
                  <input
                    className="field max-w-full"
                    aria-label={"显示名称 " + path}
                    name="name"
                    maxLength={60}
                    defaultValue={query.data?.names?.[path]}
                    placeholder={projectName(path)}
                  />
                  <button className="act" disabled={job.isPending}>
                    保存
                  </button>
                </>
              )}
            </form>
            {job.variables?.project === path && (
              <p role="status">{job.error?.message || job.data?.message}</p>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
