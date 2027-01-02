import { ChevronRight, FileText } from "lucide-react";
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
  const { path: project, total } = props;
  const recent = useQuery({
    queryKey: ["insights", "project", project],
    queryFn: ({ signal }) => read("insights", { project, limit: "5" }, signal),
  });
  const pending = useQuery({
    queryKey: ["insights", "project", project, "pending"],
    queryFn: ({ signal }) =>
      read("insights", { project, pending: "1", limit: "1" }, signal),
  });
  return (
    <section className="space-y-3 border-t border-line pt-4">
      <div className="hub-row">
        <h2>知识空间</h2>
        <span className="text-xs text-muted">
          共 {total} 条 · 已索引 {recent.data?.total ?? "…"} · 待提炼{" "}
          {pending.data?.total ?? "…"}
        </span>
        <a
          className="act ml-auto"
          href={
            "/workspace/explore?" +
            new URLSearchParams({ project, timeline: "1" })
          }
        >
          项目时间线
        </a>
      </div>
      {recent.isLoading && <TaskProgress label="正在读取项目" />}
      {(recent.error || pending.error) && (
        <p role="alert">{(recent.error || pending.error)?.message}</p>
      )}
      <div className="hub-row empty:hidden">
        {recent.data?.stats["分类"]?.map(([category, n]) => (
          <a
            className="hub-pill"
            key={category}
            href={
              "/workspace/explore?" + new URLSearchParams({ project, category })
            }
          >
            {category} · {n}
          </a>
        ))}
      </div>
      {recent.data && !recent.data.rows.length && (
        <p className="hub-empty">暂无已索引会话</p>
      )}
      {!!recent.data?.rows.length && (
        <div className="record-list">
          <table aria-label="最近会话">
            <thead>
              <tr>
                <th>最近会话</th>
                <th className="w-32">归档日期</th>
                <th className="w-40 text-right">操作</th>
              </tr>
            </thead>
            <tbody>
              {recent.data.rows.map((row) => (
                <tr key={row.id}>
                  <td>
                    <details className="session-brief">
                      <summary>
                        <ChevronRight size={15} aria-hidden="true" />
                        <span>
                          {row.alias ||
                            row.aiTitle ||
                            row.title ||
                            "未命名会话"}
                        </span>
                      </summary>
                      <p className="mt-2 text-muted whitespace-pre-wrap">
                        {row.conclusion || row.summary || "暂无摘要"}
                      </p>
                      {row.files.map((file) => (
                        <a
                          className="flex items-start gap-2 mt-2 text-xs text-accent hover:underline wrap-anywhere"
                          key={file}
                          title={file}
                          href={
                            "/workspace/explore?" +
                            new URLSearchParams({
                              project,
                              field: "文件",
                              q: file,
                            })
                          }
                        >
                          <FileText size={14} className="shrink-0" />
                          {file.startsWith(project + "/")
                            ? file.slice(project.length + 1)
                            : file}
                        </a>
                      ))}
                    </details>
                  </td>
                  <td className="text-muted tabular-nums">
                    {row.archived?.slice(0, 10)}
                  </td>
                  <td>
                    <div className="file-actions">
                      <Source id={row.id} />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <details className="hub-card">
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
    </section>
  );
}
