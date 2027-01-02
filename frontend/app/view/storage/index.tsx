"use client";
import { useFilteredList } from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";

import { manage } from "@/api";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useAction, useDashboard } from "@/hooks";
import { Toggle } from "@/components/workspace/controls";

/** @function 自动快照、增量导出和迁移复用同一个写入锁，生成文件保留在知识库
 * @return 备份与迁移进度和操作记录
 */
export default function Storage() {
  const { data } = useDashboard();
  const job = useAction();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [secureResult, setSecureResult] = useState("");
  const [snapshot, setSnapshot] = useState("");
  /** @function 密码只传给本次请求，避免进入管理操作缓存
   * @param form 密码表单
   * @param name 导入时提供已选的加密包名称
   */
  async function transfer(form: HTMLFormElement, name?: string) {
    const password = String(new FormData(form).get("password"));
    form.reset();
    setSecureResult("");
    job.reset();
    setSnapshot("");
    setBusy(true);
    try {
      const result = await manage(
        name
          ? { action: "import_snapshot", name, password }
          : { action: "package", mode: "migration", password }
      );
      setSecureResult(result.message);
      setSnapshot(result.snapshot || "");
      await client.invalidateQueries();
    } catch (error) {
      setSecureResult(error instanceof Error ? error.message : "加密迁移失败");
    } finally {
      setBusy(false);
    }
  }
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
  if (!data) return null;
  return (
    <fieldset className="space-y-5 min-w-0" disabled={job.isPending || busy}>
      {job.isPending && <TaskProgress label="正在处理，请保持页面打开" />}
      {job.error && <p role="alert">{job.error.message}</p>}
      {job.data &&
        (job.data.path ||
          ["backup", "package"].includes(job.variables.action)) && (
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
      <div className="hub-row text-muted">
        <a className="underline" href="/workspace/sync">
          同步管理 · {data.issues.length} 项异常
        </a>
        <a className="ml-auto underline" href="/workspace/settings">
          到系统设置恢复备份
        </a>
      </div>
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
        <form
          className="hub-row"
          onSubmit={(e) => {
            e.preventDefault();
            void transfer(e.currentTarget);
          }}
        >
          <input
            required
            type="password"
            className="field"
            name="password"
            autoComplete="new-password"
            minLength={12}
            maxLength={256}
            placeholder="迁移密码（至少 12 字符）"
            aria-label="迁移密码"
          />
          <button className="act">生成 AES-256 加密迁移包</button>
        </form>
        <p>
          加密需后台安装
          pyzipper，密码丢失无法找回。加密只保护导出的迁移包，导入后的本地快照为明文。
        </p>
        <p role="status" className="wrap-anywhere">
          {busy ? "正在处理加密迁移包" : secureResult}
        </p>
        <details>
          <summary>从迁移包恢复索引</summary>
          <p>
            把本人生成的迁移 ZIP 放入当前库 downloads
            目录后刷新。预检索引与个人库、公共区原件。确认后恢复本库资料，不写回客户端或配置。换机后先核对来源再同步。
          </p>
          <button
            className="act"
            onClick={() => job.mutate({ action: "open-directory" })}
          >
            打开知识库目录
          </button>
          {data.migrations?.map((name) => (
            <div className="hub-row" key={name}>
              <span className="wrap-anywhere">{name}</span>
              {name.startsWith("archive-migration-aes-") ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void transfer(e.currentTarget, name);
                  }}
                >
                  <input
                    type="password"
                    required
                    autoComplete="off"
                    className="field"
                    name="password"
                    aria-label="解密密码"
                    placeholder="迁移包密码"
                  />
                  <button className="act">解密并导入快照</button>
                </form>
              ) : (
                <button
                  className="act"
                  onClick={() => {
                    setSnapshot("");
                    job.mutate({ action: "import_snapshot", name });
                  }}
                >
                  校验并导入快照
                </button>
              )}
            </div>
          ))}
          {(snapshot || job.data?.snapshot) && (
            <form
              className="space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                setSnapshot("");
                job.mutate({
                  action: "restore",
                  name: snapshot || job.data?.snapshot,
                  confirm: String(new FormData(e.currentTarget).get("confirm")),
                });
              }}
            >
              <p>{snapshot || job.data?.snapshot}</p>
              <p>
                恢复前将备份当前库，随后替换当前会话、回收站、知识和标记。已永久删除的记录不会恢复。
              </p>
              <input
                className="field"
                name="confirm"
                placeholder="输入恢复"
                required
                pattern="恢复"
              />
              <button className="act danger">确认恢复索引和资料原件</button>
            </form>
          )}
        </details>
      </section>
      <details className="hub-card">
        <summary>最近操作 · {data.logs.length}</summary>
        <div className="hub-list">
          {!!data.logs.length && logs.controls}
          {logs.active && !logs.matched.length && (
            <p className="hub-empty">暂无匹配操作</p>
          )}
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
