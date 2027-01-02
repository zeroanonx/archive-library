"use client";
import { ProjectLabel } from "@/components/ui/project-label";
import { useFilteredList } from "@/components/workspace/list-filters";
import { Options } from "@/components/workspace/options";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { TaskProgress } from "@/components/ui/task-progress";
/** @function 从实际索引统计进入同类会话，分类调整在检索页明确选择范围后执行
 * @return 分类、标签、关键词和项目分布
 */
export default function Organize() {
  const [group, setGroup] = useState("分类");

  const { data, error, isLoading } = useQuery({
    queryKey: ["facets"],
    queryFn: ({ signal }) => read("facets", {}, signal),
  });
  const keys: Record<string, string> = {
    分类: "category",
    标签: "tag",
    关键词: "q",
    客户端: "source",
    分支: "branch",
    项目: "project",
  };
  const list = useFilteredList(data?.groups[group] || [], {
    placeholder: "查找" + group,
    text: ([v]) =>
      group === "项目" ? [v, data?.names[v], data?.display[v]] : [v],
  });
  const rows = list.page;
  return (
    <>
      <div className="hub-row">
        <div className="min-w-0 flex-1">
          <Options
            title="统计维度"
            options={Object.keys(keys)}
            value={[group]}
            change={(v) => {
              setGroup(v[0] || "分类");
              list.reset();
            }}
          />
        </div>
        <a
          className="act"
          href={
            group === "标签"
              ? "/workspace/notebook?kind=标签"
              : "/workspace/notebook?kind=分类"
          }
        >
          管理别名
        </a>
      </div>
      {list.controls}
      <p className="text-muted">
        点击名称查看会话，勾选后可批量调整分类与标签。
      </p>
      {error && <p role="alert">{error.message}</p>}
      {isLoading && <TaskProgress label="正在汇总索引" />}
      {!rows.length && !isLoading && <p className="hub-empty">没有匹配项</p>}
      <div className="grid gap-x-6 sm:grid-cols-2 tabular-nums">
        {rows.map(([v, n]) => (
          <a
            className="flex gap-3 items-center px-2 py-3 border-b border-line hover:bg-soft focus-visible:bg-soft hover:text-accent"
            key={v}
            href={
              "/workspace/explore?" +
              new URLSearchParams({
                [keys[group]]: v,
                ...(group === "关键词" ? { field: "关键词" } : {}),
              })
            }
          >
            <span className="flex-1 min-w-0 wrap-anywhere">
              {group === "项目" ? (
                <ProjectLabel
                  path={v}
                  library={{ names: data?.display, chineseNames: data?.names }}
                />
              ) : (
                v
              )}
            </span>
            <span className="hub-pill shrink-0">{n} 条</span>
          </a>
        ))}
      </div>
      {list.pager}
    </>
  );
}
