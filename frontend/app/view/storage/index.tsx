"use client";
import { useFilteredList } from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";
import { useState } from "react";
import { useAction, useDashboard } from "@/hooks";
import { Toggle } from "@/components/workspace/controls";

/** @function 同步、自动快照、增量导出和迁移复用同一个写入锁，生成文件保留在知识库
 * @return 任务状态、失败明细和操作记录
 */
export default function Storage() {
  const { data } = useDashboard();
  const job = useAction();
  const [mask, setMask] = useState(false);
  const actions: Record<string, string> = {
    delete: "永久删除",
    purge: "删除候选来源",
    trash: "移入回收站",
    recover: "还原",
    unarchive: "取消归档",
  };
  const logs = useFilteredList(data?.logs || [], {
    placeholder: "搜索操作、会话或日期",
    text: (r) => [r.at, r.id, r.title, r.result, actions[r.action]],
    fields: { 操作类型: (r) => actions[r.action] || r.action },
  });
  const issues = useFilteredList(data?.issues || [], {
    placeholder: "搜索异常原因或会话 ID",
    text: (r) => [r.id, r.reason],
  });
  if (!data) return null;
  return (
    <fieldset className="space-y-5 min-w-0" disabled={job.isPending}>
      {job.isPending && <TaskProgress label="正在处理，请保持页面打开" />}
      {job.error && <p role="alert">{job.error.message}</p>}
      {job.data &&
        (job.data.path ||
          ["sync", "backup", "package"].includes(job.variables.action)) && (
          <div className="hub-card" role="status">
            <p>{job.data.message}</p>
            {job.data.path && (
              <button
                className="act"
                onClick={() => job.mutate({ action: "open-directory" })}
              >
                打开知识库目录
              </button>
            )}
          </div>
        )}
      <section className="hub-card">
        <div className="hub-row">
          <h2 className="flex-1">同步异常 · {data.issues.length}</h2>
          <button
            className="act"
            onClick={() => job.mutate({ action: "sync" })}
          >
            {data.issues.length ? "重新同步并重试" : "立即同步"}
          </button>
        </div>
        <p className="text-muted">
          同步会检查全部已接入来源，保留异常会话的已有索引。定时任务可在
          <a className="text-accent underline" href="/workspace/sync">
            同步管理
          </a>
          设置。
        </p>
        <HostTask kind="sync" />
        {!!data.issues.length && issues.controls}
        {issues.active && !issues.matched.length && <p>暂无匹配异常</p>}
        {issues.page.map((r, i) => (
          <p key={i}>
            {r.id} · {r.reason}
          </p>
        ))}
        {issues.pager}
      </section>
      <section className="hub-card">
        <h2>Markdown 导出</h2>
        <p className="text-muted">
          写入知识库 downloads
          目录。首次增量导出包含全部会话，之后只包含新增和修改项。脱敏与原文分别记录进度。
        </p>
        <Toggle label="脱敏并排除图片" value={mask} change={setMask} />
        <div className="hub-row">
          <button
            className="act primary"
            onClick={() =>
              job.mutate({
                action: "package",
                mode: "incremental",
                redact: mask,
              })
            }
          >
            增量导出
          </button>
          <button
            className="act"
            onClick={() =>
              job.mutate({ action: "package", mode: "full", redact: mask })
            }
          >
            全量导出并重设基线
          </button>
        </div>
      </section>
      <section className="hub-card">
        <h2>索引备份</h2>
        <p className="text-muted">
          每天首次同步后自动备份，保留份数填 0
          关闭。自动轮换仅影响所选子目录的自动备份，不包含图片和客户端原件。
        </p>
        <form
          className="hub-row"
          onSubmit={(e) => {
            e.preventDefault();
            const values = new FormData(e.currentTarget);
            job.mutate({
              action: "backup_policy",
              keep: Number(values.get("keep")),
              folder: String(values.get("folder")),
            });
          }}
        >
          <label>
            backups /{" "}
            <input
              className="field w-32"
              required
              name="folder"
              pattern="[a-zA-Z0-9_\-]{1,40}"
              defaultValue={data.policy.folder}
              aria-label="备份子目录"
            />
          </label>
          <label>
            保留{" "}
            <input
              className="field w-20"
              name="keep"
              type="number"
              min={0}
              max={90}
              required
              defaultValue={data.policy.keep}
            />{" "}
            份
          </label>
          <button className="act">保存设置</button>
          <button
            className="act"
            type="button"
            onClick={() => job.mutate({ action: "backup" })}
          >
            立即备份索引
          </button>
        </form>
      </section>
      <section className="hub-card">
        <h2>迁移与完整备份</h2>
        <p className="text-muted">
          明文 ZIP 包含 SQLite 快照（含回收站）、配置、标签、在库会话
          Markdown、可读取图片及可核实的独立来源。共享客户端库不会整体复制。迁移包不脱敏，请妥善保管。
        </p>
        <button
          className="act"
          onClick={() => job.mutate({ action: "package", mode: "migration" })}
        >
          生成迁移包
        </button>
      </section>
      <details className="hub-card">
        <summary>最近操作 · {data.logs.length}</summary>
        <div className="hub-list">
          {!!data.logs.length && logs.controls}
          {logs.active && !logs.matched.length && <p>暂无匹配操作</p>}
          {logs.page.map((r, i) => (
            <div key={i}>
              <b>{r.title || r.id}</b>
              <p>
                {r.at} · {actions[r.action] || r.action} · {r.result}
              </p>
            </div>
          ))}
        </div>
        {logs.pager}
      </details>
    </fieldset>
  );
}
