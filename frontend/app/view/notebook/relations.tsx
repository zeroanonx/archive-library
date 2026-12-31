import type { Card, Library } from "@/type";
import { ProjectLabel } from "@/components/ui/project-label";
import { Source } from "@/components/workspace/controls";
/** @function 仅绘制用户确认关联的路径和证据，保留同名项目的独立入口
 * @param props 当前筛选范围内的条目
 * @return 由项目、知识条目、原始会话组成的关系图
 */
export function Relations(props: { rows: Card[]; library?: Library }) {
  const connected = props.rows.filter((c) => c.paths.length || c.ids.length);
  if (!connected.length) return null;
  return (
    <details className="hub-card">
      <summary>知识关系图 · {connected.length} 条</summary>
      <div className="grid grid-cols-3 gap-2 text-center text-xs text-muted">
        <span>项目</span>
        <span>知识</span>
        <span>证据</span>
      </div>
      {connected.map((c) => (
        <div
          key={c.key}
          className="grid grid-cols-[1fr_8%_1fr_8%_1fr] items-center text-center text-xs wrap-anywhere"
        >
          <div className="grid gap-1">
            {c.paths.map((path) => (
              <a
                key={path}
                title={path}
                className="rounded-lg bg-soft p-2 hover:text-accent"
                href={
                  "/workspace/explore?" + new URLSearchParams({ project: path })
                }
              >
                <ProjectLabel path={path} library={props.library} />
              </a>
            ))}
          </div>
          <div className={c.paths.length ? "border-t border-line" : ""} />
          <div className="bg-wash text-accent font-semibold rounded-lg p-2">
            {c.title}
          </div>
          <div className={c.ids.length ? "border-t border-line" : ""} />
          <div className="grid gap-1">
            {c.ids.map((id) => (
              <div className="rounded-lg bg-soft p-2" key={id} title={id}>
                {id.slice(-8)}
                <br />
                <Source id={id} />
              </div>
            ))}
          </div>
        </div>
      ))}
    </details>
  );
}
