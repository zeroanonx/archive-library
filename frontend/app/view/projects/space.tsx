import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { HostTask } from "@/components/host-task";
import { Source } from "@/components/workspace/controls";
import { TaskProgress } from "@/components/ui/task-progress";
import { read } from "@/api";

/** @function 展开项目时查询已索引动态与待处理数，分析视角和任务内容由用户及宿主决定
 * @param props 原始项目路径和活跃会话数
 * @return 项目动态、知识范围、交接和项目级问答
 */
export function ProjectSpace(props: { path: string; total: number }) {
  const [open, setOpen] = useState(false);
  const { path: project, total } = props;
  const recent = useQuery({
    queryKey: ["insights", "project", project],
    enabled: open,
    queryFn: ({ signal }) => read("insights", { project, limit: "5" }, signal),
  });
  const pending = useQuery({
    queryKey: ["insights", "project", project, "pending"],
    enabled: open,
    queryFn: ({ signal }) =>
      read("insights", { project, pending: "1", limit: "1" }, signal),
  });
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>项目知识空间</summary>
      {open && (
        <div className="space-y-3">
          {recent.isLoading && <TaskProgress label="正在读取项目" />}
          {(recent.error || pending.error) && (
            <p role="alert">{(recent.error || pending.error)?.message}</p>
          )}
          <p>
            共 {total} 条 · 已索引 {recent.data?.total ?? "…"} · 待提炼{" "}
            {pending.data?.total ?? "…"}
          </p>
          <div className="hub-row">
            <a
              className="act"
              href={
                "/workspace/explore?" +
                new URLSearchParams({ project, timeline: "1" })
              }
            >
              项目时间线
            </a>
            {recent.data?.stats["分类"]?.map(([category, n]) => (
              <a
                className="hub-pill"
                key={category}
                href={
                  "/workspace/explore?" +
                  new URLSearchParams({ project, category })
                }
              >
                {category} · {n}
              </a>
            ))}
          </div>
          {recent.data?.rows.map((row) => (
            <div key={row.id}>
              <div className="hub-row">
                <time>{row.archived?.slice(0, 10)}</time>
                <b>{row.alias || row.aiTitle || row.title}</b>
                <Source id={row.id} />
              </div>
              <p>{row.conclusion || row.summary}</p>
              {row.files.map((file) => (
                <a
                  key={file}
                  className="hub-pill"
                  href={
                    "/workspace/explore?" +
                    new URLSearchParams({ project, field: "文件", q: file })
                  }
                >
                  {file}
                </a>
              ))}
            </div>
          ))}
          <details>
            <summary>跨客户端交接、项目报告与问题复盘</summary>
            <p>
              问题可编辑，生成前请核对本机项目范围。已有进行中的提问时先在任务中心处理。
            </p>
            <HostTask
              kind="ask"
              questionScope={{ filters: { project } }}
              initialQuestion="为下一位接手者整理这个项目。按原文概括目标、已确认的约束和决策、解决过的问题与无效尝试、涉及文件、未完成事项及建议的下一步。区分已实现、已验证与仅有计划的内容，附会话 ID 与行号，矛盾处列出双方证据。"
            />
          </details>
        </div>
      )}
    </details>
  );
}
