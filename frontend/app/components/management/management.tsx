"use client";
import { useDashboard } from "@/hooks";
import { useToast } from "@/components/ui/toast";

import { ProjectLabel } from "@/components/ui/project-label";
import {
  useFilteredList,
  sourceLabel,
  ListSelection,
} from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";
import webPackage from "../../../package.json";
import {
  ClientSetup,
  Organize,
  Collect,
  LibraryTools,
} from "@/components/management/library-tools";
import { Appearance } from "@/components/management/appearance";
import {
  isBackdrop,
  ProjectPicker,
  Tick,
  TimePicker,
} from "@/components/ui/controls";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  X,
  Type,
  Trash2,
  Trash,
  RotateCcw,
  ArchiveRestore,
  RefreshCw,
  Database,
  FolderMinus,
  FolderOpen,
  MessagesSquare,
  Files,
  ChevronDown,
  AlertTriangle,
  Archive,
} from "lucide-react";
import { manage, read } from "@/api";
import { sessionTitle } from "@/utils";
import type {
  Session,
  Outcome,
  Finding,
  Library,
  Operation,
  Overview,
} from "@/type";

export type Panel =
  "clients" | "tools" | "collect" | "trash" | "sync" | "settings" | "actions";
/** @enum 只需短提示的操作，批量失败和需要后续处理的结果留在页面内 */
const briefActions = new Set([
  "label",
  "open-directory",
  "automatic",
  "schedule",
  "include",
  "exclude",
  "dismiss",
  "reinstate",
  "recover",
  "trash",
  "unarchive",
  "remove-images",
  "delete",
  "purge",
]);
type Confirm = {
  operation: Operation;
  label: string;
  hint: string;
  phrase?: string;
  items?: Finding[];
};

/** *********************************** S 归档管理 **************************************** */
/**
 * @function 在工作区页面和会话操作窗口中处理管理动作，确认时冻结目标集合，避免重新查询改变删除范围
 * @param props 当前面板、选中会话、项目元数据与关闭及清除选择回调
 * @return 独立管理页面或会话操作弹窗，写入期间锁定表单
 */
export function Management(props: {
  panel: Panel;
  rows?: Session[];
  library?: Library;
  close?: () => void;
  clear?: () => void;
}) {
  const { panel, rows = [], library, close, clear } = props;
  const notify = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  /** @function 让确认和执行反馈始终出现在可见区域 */
  function showStart() {
    if (panel === "actions") body.current?.scrollTo(0, 0);
    else body.current?.closest(".hub-content")?.scrollTo(0, 0);
  }
  const client = useQueryClient();
  const [ids, setIds] = useState<string[]>([]);
  const [confirm, setConfirm] = useState<Confirm>();
  const [phrase, setPhrase] = useState("");

  const [projects, setProjects] = useState<string[]>([]);
  const [included, setIncluded] = useState<string[]>([]);
  const overview = useQuery({
    queryKey: ["overview"],
    enabled: panel === "settings" || panel === "sync" || panel === "collect",
    queryFn: ({ signal }) => read("overview", {}, signal),
  });
  const bin = useQuery({
    queryKey: ["trash"],
    queryFn: ({ signal }) => read("sessions", { trash: "1" }, signal),
    enabled: panel === "trash",
  });
  const [progress, setProgress] = useState<{
    label: string;
    done?: number;
    total?: number;
  }>({ label: "正在处理" });
  const [retry, setRetry] = useState<{
    action: "delete" | "purge";
    rows: Finding[];
  }>();
  const task = useMutation({
    // 收录沿用每次 500 条的接口上限，串行提交以复用同步锁；其他操作不分批。
    mutationFn: async (operation: Operation): Promise<Outcome> => {
      if (operation.action === "delete" || operation.action === "purge") {
        // 进度仅读取本批请求；网络失败不自动重试破坏性操作。
        const request = crypto.randomUUID();
        const controller = new AbortController();
        const timer = setInterval(() => {
          void read("progress", {}, controller.signal)
            .then((result) => {
              if (result.request === request && !controller.signal.aborted)
                setProgress({
                  label: "已处理会话",
                  done: result.done,
                  total: result.total,
                });
            })
            .catch(() => {
              /* 以删除请求的最终返回为准 */
            });
        }, 800);
        try {
          return await manage({ ...operation, request });
        } finally {
          clearInterval(timer);
          controller.abort();
        }
      }
      const ids = operation.ids;
      if (operation.action !== "collect" || !ids || ids.length <= 500)
        return manage(operation);
      const failed: NonNullable<Outcome["failed"]> = [];
      for (let i = 0; i < ids.length; i += 500) {
        setProgress({
          label: "正在收录第 " + (i / 500 + 1) + " 批",
          done: i,
          total: ids.length,
        });
        try {
          const result = await manage({
            ...operation,
            ids: ids.slice(i, i + 500),
          });
          failed.push(...(result.failed || []));
        } catch (error) {
          return {
            message:
              "收录中断。前 " +
              i +
              " 条中成功 " +
              (i - failed.length) +
              " 条，失败 " +
              failed.length +
              " 条。请核对刷新后的候选列表。" +
              (error instanceof Error ? error.message : ""),
            failed,
          };
        }
      }
      return {
        message:
          "已收录 " +
          (ids.length - failed.length) +
          " 条，失败 " +
          failed.length +
          " 条",
        failed,
      };
    },
    onMutate: (operation) => {
      setProgress({
        label:
          operation.action === "update"
            ? "正在检查正式版，发现新版后将自动下载并安装…"
            : "正在处理",
      });
      if (!briefActions.has(operation.action)) showStart();
    },
    onError: showStart,
    retry: false,
    onSuccess: async (result, operation) => {
      if (briefActions.has(operation.action) && !result.failed?.length) {
        // 会话操作成功后关闭原生模态层，让提示在主页面持续显示。
        if (panel === "actions") ref.current?.close();
        notify(result.message);
      } else showStart();
      if (operation.action === "delete" || operation.action === "purge") {
        const failed = new Set(result.failed?.map((item) => item.id));
        const items = confirm?.items?.filter((item) => failed.has(item.id));
        if (items?.length) setRetry({ action: operation.action, rows: items });
      }
      // 打开系统文件夹不改变归档数据，保留设置面板中的未提交选择。
      if (
        operation.action === "open-directory" ||
        operation.action === "update"
      )
        return;
      // 图片清理只影响阅读区与检测结果，保留当前会话和筛选。
      if (operation.action === "remove-images") {
        await Promise.all(
          ["inspect", "pictures", "messages"].map((key) =>
            client.invalidateQueries({ queryKey: [key] })
          )
        );
        return;
      }
      if (operation.action === "clients") {
        await client.invalidateQueries();
        location.assign("/workspace/collect");
        return;
      }
      if (
        [
          "label",
          "collect",
          "automatic",
          "dismiss",
          "reinstate",
          "purge",
        ].includes(operation.action)
      ) {
        setConfirm(undefined);
        setPhrase("");
        await client.invalidateQueries({ queryKey: ["sessions"] });
        if (operation.action === "label") {
          close?.();
          return;
        }
        await Promise.all(
          ["overview", "candidates", "library", "dashboard"].map((key) =>
            client.invalidateQueries({ queryKey: [key] })
          )
        );
        return;
      }
      setConfirm(undefined);
      setPhrase("");
      setProjects([]);
      setIncluded([]);
      setIds([]);
      clear?.();
      await client.invalidateQueries();
      if (panel === "actions" && !result.failed?.length) close?.();
    },
  });
  // 每次重新选择都按完整版本预检，阻塞项不会被静默剔除或自动确认。
  const deletion =
    confirm?.operation.action === "delete" ||
    confirm?.operation.action === "purge";
  const check = useQuery({
    queryKey: ["preflight", confirm?.operation],
    enabled: deletion,
    staleTime: 0,
    queryFn: () =>
      manage({
        ...confirm?.operation,
        action: "preflight",
        candidate: confirm?.operation.action === "purge",
      }),
  });
  const blocked = check.data?.blocked ?? [];
  const pending = task.isPending;
  const info = overview.data;
  const excluded = useFilteredList(info?.excluded || [], {
    placeholder: "搜索已排除的项目或路径",
    text: (path) => [
      path,
      library?.names?.[path],
      library?.chineseNames?.[path],
    ],
    onFilter: () => setIncluded([]),
  });
  const backups = useFilteredList(info?.backups || [], {
    placeholder: "搜索备份文件名或日期",
    text: (name) => [name],
  });
  const error = task.error || overview.error || bin.error;
  const trash = panel === "trash";

  const binList = useFilteredList(bin.data || [], {
    placeholder: "搜索回收站中的标题、项目或 ID",
    projects: library,
    text: (r) => [
      r.title,
      r.alias,
      r.project,
      r.id,
      library?.names?.[r.project || ""],
      library?.chineseNames?.[r.project || ""],
    ],
    fields: { 客户端: sourceLabel, 项目: (r) => r.project || "未指定项目" },
    onFilter: () => setIds([]),
  });
  const logs = useFilteredList(overview.data?.logs || [], {
    placeholder: "同步时间或异常原因",
    text: (r) => [r.at, r.detail],
    fields: { 同步状态: (r) => (r.pending ? "待处理" : "已完成") },
  });
  const visible = binList.matched;
  const selected = trash ? visible.filter((r) => ids.includes(r.id)) : rows;
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  /** @function 提交时只使用已展示的会话版本，来源永久删除必须逐批输入确认词
   * @param action 回收、还原、取消归档或永久删除
   * @param targets 清空回收站传入全部页快照，其他操作仅使用指定或勾选的会话
   */
  function prepare(
    action: "trash" | "recover" | "unarchive" | "delete" | "dismiss" | "purge",
    targets: Finding[] = selected
  ) {
    showStart();
    const count = targets.length;
    const labels = {
      dismiss: "从候选移除",
      purge: "永久删除候选来源",
      trash: "移入回收站",
      recover: "还原会话",
      unarchive: "取消归档",
      delete: "永久删除并清理来源",
    };
    const hints = {
      dismiss: "保留客户端原始记录，停止后续收录。可在「已移除」中恢复候选。",
      purge:
        "将直接删除选中的本地原始会话文件或客户端数据库记录。候选尚未收录，知识库备份不能恢复这些内容。请先退出来源客户端。此操作不可撤销。",
      trash: "暂停同步并隐藏所选会话，来源保留，可从回收站还原。",
      recover: "恢复索引中的会话，下次同步将重新检查来源。",
      unarchive:
        "移出本库。Codex、Cursor 和 OpenCode 同时解除本地归档，其余手动收录的来源只停止收录。原始对话将保留。",
      delete:
        "将永久删除所选会话的本地原始记录及归档索引。导入项会删除 inbox 文件。请先关闭相关客户端以避免写入冲突。云端、已有备份和其他副本不受影响。此操作不可撤销。",
    };
    setRetry(undefined);
    task.reset();
    setPhrase("");
    setConfirm({
      operation: {
        action,
        trash,
        rows: targets.map(({ id, signature }) => ({ id, signature })),
      },
      items: targets,
      label:
        trash && action === "delete" && targets === bin.data
          ? "清空回收站并删除来源"
          : labels[action],
      hint:
        (trash && action === "delete" && targets === bin.data
          ? "将清空整个回收站，包含所有分页及筛选外的会话。"
          : "") + hints[action],
      phrase:
        action === "purge"
          ? "删除来源 " + count
          : action === "delete"
            ? "删除 " + count
            : undefined,
    });
  }
  const actions = (
    <div
      className={
        trash ? "archive-actions" : "session-commands archive-commands"
      }
    >
      {trash ? (
        <button className="act" onClick={() => prepare("recover")}>
          <RotateCcw />
          还原
        </button>
      ) : (
        <>
          <button className="act" onClick={() => prepare("trash")}>
            <Trash2 />
            移入回收站
          </button>
          <button className="act" onClick={() => prepare("unarchive")}>
            <ArchiveRestore />
            取消归档
          </button>
        </>
      )}
      <button className="act danger" onClick={() => prepare("delete")}>
        <Trash />
        永久删除含来源
      </button>
    </div>
  );
  const content = (
    <div ref={body} className="manager-body space-y-5">
      {overview.isLoading && <TaskProgress label="正在读取管理信息" />}
      {panel !== "actions" && confirm && <h2>{confirm.label}</h2>}
      {panel === "collect" && !confirm && (
        <a
          className="inline-flex items-center gap-2 text-accent font-medium"
          href="/workspace/clients"
        >
          管理客户端 →
        </a>
      )}
      {error && <p className="text-critical wrap-anywhere">{error.message}</p>}
      {pending && <TaskProgress {...progress} />}
      {task.data &&
        (!briefActions.has(task.variables.action) ||
          !!task.data.failed?.length) && (
          <div role="status" className="rounded-lg p-3 bg-soft break-all">
            {task.data.message}
            {retry && (
              <button
                className="act ml-2"
                onClick={() => prepare(retry.action, retry.rows)}
              >
                重新核对失败项
              </button>
            )}
            <div className="max-h-[20dvh] overflow-auto">
              {task.data.failed?.map((f) => (
                <p className="text-critical" key={f.id}>
                  {f.id} · {f.reason}
                </p>
              ))}
            </div>
          </div>
        )}
      <fieldset
        disabled={pending}
        className={
          panel === "actions" && !confirm
            ? "min-w-0 space-y-3"
            : "min-w-0 space-y-6"
        }
      >
        {panel === "clients" && <ClientSetup save={task.mutate} />}
        {panel === "collect" && info && library && (
          <div hidden={!!confirm} className="space-y-4">
            {library.clients.some((key) => key !== "codex") ? (
              <Collect
                library={library}
                connected={library.clients}
                prepare={prepare}
                automatic={info.automatic}
                save={task.mutate}
              />
            ) : (
              <p>
                暂无可手动收录的客户端。Codex
                接入时收录历史主会话，后续新增会话请先在 Codex 归档。
              </p>
            )}
          </div>
        )}
        {panel === "tools" && (
          <div hidden={!!confirm} className="space-y-5">
            <LibraryTools
              library={library}
              locate={(id) => {
                sessionStorage.setItem("archive-target", id);
                location.assign("/");
              }}
              prepare={prepare}
              save={task.mutate}
            />
          </div>
        )}
        {confirm ? (
          <>
            <div className="flex gap-2 rounded-lg bg-critical/5 text-critical p-3 leading-5">
              <AlertTriangle size={16} className="shrink-0 mt-0.5" />
              {confirm.hint}
            </div>
            {confirm.items && (
              <Targets library={library} rows={confirm.items} />
            )}
            {deletion && (
              <div role="status" className="space-y-2">
                {check.isFetching ? (
                  <TaskProgress label="正在核对来源" />
                ) : (
                  check.error?.message || check.data?.message
                )}
                {check.data?.children && (
                  <details className="text-critical">
                    <summary>核对将同时删除的 OpenCode 子会话</summary>
                    <div className="max-h-40 overflow-auto wrap-anywhere">
                      {Object.entries(check.data.children).map(
                        ([root, tree]) => (
                          <section key={root}>
                            <b>{root}</b>
                            {tree.map(([id, parent]) => (
                              <p key={id}>
                                {parent} → {id}
                              </p>
                            ))}
                          </section>
                        )
                      )}
                    </div>
                  </details>
                )}
                <div className="max-h-40 overflow-auto">
                  {blocked.map((item) => (
                    <p className="text-critical wrap-anywhere" key={item.id}>
                      {item.id} · {item.reason}
                    </p>
                  ))}
                </div>
                {blocked.length > 0 && !!check.data?.ready?.length && (
                  <button
                    className="act"
                    onClick={() =>
                      prepare(
                        confirm.operation.action === "purge"
                          ? "purge"
                          : "delete",
                        confirm.items?.filter((i) =>
                          check.data?.ready?.includes(i.id)
                        )
                      )
                    }
                  >
                    仅重新预览可继续的 {check.data.ready.length} 条
                  </button>
                )}
              </div>
            )}
            {confirm.phrase && (
              <label className="block">
                请输入「{confirm.phrase}」确认
                <input
                  autoComplete="off"
                  aria-label="确认词"
                  className="field block w-full mt-2"
                  value={phrase}
                  onChange={(e) => setPhrase(e.target.value)}
                />
              </label>
            )}
            <div className="flex justify-end gap-2">
              <button
                className="act"
                onClick={() => {
                  task.reset();
                  setConfirm(undefined);
                  setPhrase("");
                }}
              >
                取消
              </button>
              <button
                className={
                  "act " + (confirm.phrase ? "destructive" : "primary")
                }
                disabled={
                  (deletion &&
                    (!check.isSuccess ||
                      check.isFetching ||
                      blocked.length > 0)) ||
                  (!!confirm.phrase && phrase !== confirm.phrase)
                }
                onClick={() =>
                  task.mutate({
                    ...confirm.operation,
                    confirm: phrase,
                    children: deletion ? check.data?.children : undefined,
                  })
                }
              >
                确认{confirm.label}
              </button>
            </div>
          </>
        ) : (
          <>
            {panel === "actions" && !task.data && (
              <>
                {rows.length === 1 ? (
                  <div>
                    <h3 className="break-all">
                      {rows[0].alias || sessionTitle(rows[0].title)}
                    </h3>
                    <details className="text-xs text-muted mt-2">
                      <summary className="truncate">
                        <ProjectLabel
                          path={rows[0].project}
                          library={library}
                        />{" "}
                        · {rows[0].archived?.slice(0, 10)}
                      </summary>
                      <div className="mt-2 leading-5 break-all">
                        {rows[0].project}
                        <br />
                        {rows[0].id}
                        <br />
                        {rows[0].archived?.slice(0, 19).replace("T", " ")}
                      </div>
                    </details>
                  </div>
                ) : (
                  <Targets library={library} rows={rows} />
                )}
                {rows.length === 1 && (
                  <Organize row={rows[0]} save={task.mutate} />
                )}
                <HostTask kind="selection" rows={rows} />
                {actions}
              </>
            )}
            {trash && (
              <>
                {binList.controls}
                <div className="sticky top-0 z-10 bg-surface py-2 border-b border-line">
                  <div className="hub-row">
                    {/* 清空使用全库回收站快照，不跟随当前页、勾选项或筛选条件。 */}
                    <ListSelection
                      page={binList.page}
                      matched={visible}
                      selected={ids}
                      change={setIds}
                    />
                    <span>
                      已选 {selected.length} / {visible.length}
                    </span>
                    <button
                      className="act danger ml-auto"
                      disabled={
                        pending ||
                        bin.isFetching ||
                        !bin.isSuccess ||
                        !bin.data?.length
                      }
                      onClick={() => prepare("delete", bin.data)}
                    >
                      清空回收站并删除来源（{bin.data?.length ?? 0}）
                    </button>
                  </div>
                  {!!selected.length && actions}
                </div>
                <div className="divide-y divide-line">
                  {binList.page.map((row) => (
                    <label
                      key={row.id}
                      className="flex items-center gap-3 py-3 cursor-pointer"
                    >
                      <Tick
                        name={"选择 " + (row.alias || sessionTitle(row.title))}
                        checked={ids.includes(row.id)}
                        change={(checked) =>
                          setIds(
                            checked
                              ? [...ids, row.id]
                              : ids.filter((id) => id !== row.id)
                          )
                        }
                      />
                      <span className="min-w-0">
                        <span className="block truncate">
                          {row.alias || sessionTitle(row.title)}
                        </span>
                        <small className="block truncate text-muted">
                          <ProjectLabel path={row.project} library={library} />{" "}
                          · {row.archived?.slice(0, 10)}
                        </small>
                      </span>
                    </label>
                  ))}
                  {!visible.length && (
                    <p className="text-center text-muted py-10">
                      <Trash2 size={28} className="mx-auto mb-3" />
                      {bin.isPending ? (
                        <TaskProgress label="正在读取回收站" />
                      ) : binList.active ? (
                        "没有匹配的回收记录"
                      ) : (
                        "没有回收记录"
                      )}
                    </p>
                  )}
                </div>
                {binList.pager}
              </>
            )}
            {info && panel === "sync" && (
              <>
                <div className="flex justify-between items-center">
                  <b>从本机来源更新索引</b>
                  <button
                    className="act primary"
                    onClick={() => task.mutate({ action: "sync" })}
                  >
                    <RefreshCw />
                    立即同步
                  </button>
                </div>
                <SyncIssues />
                <Schedule
                  key={JSON.stringify(info.schedule)}
                  schedule={info.schedule}
                  save={task.mutate}
                />
                <a className="act" href="/workspace/storage">
                  备份与迁移
                </a>
                <h3>同步日志</h3>
                {!info.logs.length && (
                  <p className="text-muted">暂无记录，首次同步后显示。</p>
                )}
                {!!info.logs.length && logs.controls}
                {logs.active && !logs.matched.length && <p>暂无匹配日志</p>}
                {logs.page.map((log, i) => (
                  <details key={i} className="break-all text-xs">
                    <summary className="cursor-pointer leading-6 flex gap-2 items-center">
                      {log.at.slice(0, 19).replace("T", " ")} · 新增 {log.added}{" "}
                      · 更新 {log.refreshed - log.added} · 待处理 {log.pending}
                      <ChevronDown size={14} className="ml-auto" />
                    </summary>
                    {log.pending
                      ? JSON.parse(log.detail).map(
                          ([id, reason]: string[], j: number) => (
                            <p className="py-1" key={j}>
                              {id} · {reason}
                            </p>
                          )
                        )
                      : "同步完成"}
                  </details>
                ))}
                {logs.pager}
              </>
            )}
            {info && panel === "settings" && (
              <>
                <div className="stats">
                  {[
                    {
                      label: "会话",
                      value: info.sessions,
                      Symbol: MessagesSquare,
                    },
                    { label: "记录", value: info.messages, Symbol: Files },
                    { label: "总字数", value: info.characters, Symbol: Type },
                    { label: "回收站", value: info.trash, Symbol: Trash2 },
                    {
                      label: "索引大小",
                      value: (info.size / 1048576).toFixed(1) + " MB",
                      Symbol: Database,
                    },
                  ].map(({ label, value, Symbol }) => (
                    <div key={label}>
                      <span>
                        <Symbol size={15} />
                        {label}
                      </span>
                      <strong>{value.toLocaleString("zh-CN")}</strong>
                    </div>
                  ))}
                </div>
                <p className="text-muted text-xs">
                  总字数按已归档正文与代码补丁的字符数统计，含空格和换行，不含标题、附件原件和回收站。
                </p>
                <div className="setting-group">
                  <h3>知识库位置</h3>
                  <button
                    type="button"
                    disabled={pending}
                    className="flex w-full items-center gap-3 rounded-xl border border-line bg-surface p-3 text-left hover:bg-soft flex-wrap"
                    onClick={() => task.mutate({ action: "open-directory" })}
                  >
                    <FolderOpen size={18} className="shrink-0 text-muted" />
                    <span className="min-w-0 flex-1 basis-48 wrap-anywhere font-mono text-[13px]">
                      {info.directory}
                    </span>
                    <span className="ml-auto text-[13px] font-medium text-accent">
                      打开文件夹
                    </span>
                  </button>
                </div>
                <Appearance />
                <div className="setting-group">
                  <div className="flex gap-2 items-center justify-between flex-wrap">
                    <h3>
                      <RefreshCw size={17} />
                      插件更新{" "}
                      <span className="text-xs text-muted font-normal">
                        v{webPackage.version}
                      </span>
                    </h3>
                    <button
                      className="act"
                      disabled={pending}
                      onClick={() => {
                        task.mutate({ action: "update" });
                      }}
                    >
                      检查并更新
                    </button>
                  </div>
                  <p className="text-muted">
                    {info.git_install
                      ? "从 GitHub 安装最新正式版。有未提交的改动时会停止更新。"
                      : "自动下载并校验 GitHub 正式版，安装后重新打开网页。保留知识库和同步设置。"}
                  </p>
                </div>
                <div className="setting-group">
                  <h3>
                    <FolderMinus size={17} />
                    排除项目
                  </h3>
                  <p className="text-muted">
                    保留已有索引，跳过这些项目后续的新增和更新。
                  </p>
                  <div className="flex gap-2 items-start">
                    <ProjectPicker
                      names={library?.names}
                      chineseNames={library?.chineseNames}
                      value={projects}
                      change={setProjects}
                      options={(library?.projects || []).filter(
                        (p) => !info.excluded.includes(p.path)
                      )}
                    />
                    <button
                      className="act primary"
                      disabled={!projects.length}
                      onClick={() => {
                        task.mutate({
                          action: "exclude",
                          projects,
                        });
                      }}
                    >
                      排除
                      {projects.length > 1 ? " " + projects.length + " 项" : ""}
                    </button>
                  </div>
                  {!!info.excluded.length && excluded.controls}
                  {excluded.active && !excluded.matched.length && (
                    <p>暂无匹配项目</p>
                  )}
                  {!!excluded.matched.length && (
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        className="act"
                        onClick={() =>
                          setIncluded(
                            included.length === excluded.matched.length
                              ? []
                              : excluded.matched
                          )
                        }
                      >
                        {included.length === excluded.matched.length
                          ? "取消全选"
                          : "全选筛选结果"}
                      </button>
                      {!!included.length && (
                        <button
                          className="act"
                          onClick={() =>
                            task.mutate({
                              action: "include",
                              projects: included,
                            })
                          }
                        >
                          重新收录 {included.length} 项
                        </button>
                      )}
                    </div>
                  )}
                  {excluded.page.map((path) => (
                    <div
                      className="flex items-center gap-2 justify-between"
                      key={path}
                    >
                      <Tick
                        name={"选择项目 " + (path || "未指定项目")}
                        checked={included.includes(path)}
                        change={(v) =>
                          setIncluded(
                            v
                              ? [...included, path]
                              : included.filter((p) => p !== path)
                          )
                        }
                      />
                      <span className="break-all flex-1">
                        <ProjectLabel path={path} library={library} />
                        <span className="block text-muted text-xs">{path}</span>
                      </span>
                      <button
                        className="act"
                        onClick={() =>
                          task.mutate({ action: "include", project: path })
                        }
                      >
                        重新收录
                      </button>
                    </div>
                  ))}
                  {excluded.pager}
                </div>
                <div className="setting-group">
                  <div className="flex items-center justify-between">
                    <h3>
                      <Database size={17} />
                      索引备份
                    </h3>
                    <button
                      className="act"
                      onClick={() => task.mutate({ action: "backup" })}
                    >
                      <Archive />
                      立即备份
                    </button>
                  </div>
                  <p className="text-muted">
                    备份以明文保存在知识库的 backups
                    目录，不含来源文件。请妥善保管。
                  </p>
                  {!!info.backups.length && backups.controls}
                  {backups.active && !backups.matched.length && (
                    <p>暂无匹配备份</p>
                  )}
                  {backups.page.map((name) => (
                    <div
                      className="flex justify-between gap-2 items-center"
                      key={name}
                    >
                      <span className="break-all text-xs">{name}</span>
                      <button
                        className="act"
                        onClick={() => {
                          task.reset();
                          setConfirm({
                            operation: { action: "restore", name },
                            label: "恢复备份",
                            phrase: "恢复",
                            hint:
                              "将先备份当前索引，再恢复会话、回收站和项目排除列表。不会恢复已永久删除的会话或写入原始客户端。备份文件为 " +
                              name,
                          });
                        }}
                      >
                        恢复
                      </button>
                    </div>
                  ))}
                  {backups.pager}
                </div>
              </>
            )}
          </>
        )}
      </fieldset>
    </div>
  );
  if (panel !== "actions")
    return (
      <section className="manager hub-manager" data-panel={panel}>
        {content}
      </section>
    );
  return (
    <dialog
      ref={ref}
      className="manager"
      data-panel={panel}
      aria-label="会话操作"
      onClick={(event) => {
        if (!pending && isBackdrop(event)) close?.();
      }}
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) close?.();
      }}
    >
      <div className="manager-title">
        <span>
          <Archive size={16} />
        </span>
        <h2 className="text-base font-semibold">
          {confirm?.label || "会话操作"}
        </h2>
        <a data-task-center className="act ml-auto" href="/workspace/jobs">
          AI 领取任务
        </a>
        <button
          aria-label="关闭管理窗口"
          disabled={pending}
          className="icon ml-auto"
          onClick={close}
        >
          <X size={18} />
        </button>
      </div>
      {content}
    </dialog>
  );
}
/** *********************************** E 归档管理 **************************************** */

/** *********************************** S 操作明细 **************************************** */
/** @function 逐项展示即将操作的来源和会话，避免同名误选
 * @param props 本批次会话
 * @return 可滚动的目标清单
 */
function Targets(props: { rows: Finding[]; library?: Library }) {
  return (
    <div>
      <h3>已选 {props.rows.length} 条会话</h3>
      <div className="selection-list max-h-[min(26dvh,220px)] overflow-auto divide-y divide-line">
        {props.rows.map((r) => (
          <div key={r.id} className="py-2 break-all">
            <div>{r.alias || sessionTitle(r.title)}</div>
            <div className="mt-1 text-xs leading-5 text-muted">
              <div className="flex flex-wrap gap-x-4">
                <span className="min-w-0 flex-1 basis-40">
                  <ProjectLabel path={r.project} library={props.library} />
                  <span className="block">{r.project}</span>
                </span>
                <time className="tabular-nums">
                  {r.archived?.slice(0, 19).replace("T", " ")}
                </time>
              </div>
              <div className="font-mono select-text">
                {r.id.includes(":") ? r.id : "codex:" + r.id}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
/** @function 仅在同步页读取最近完整同步的异常，未返回数据时不显示零异常
 * @return 异常列表、筛选和宿主诊断入口
 */
function SyncIssues() {
  const { data, error } = useDashboard();
  const issues = useFilteredList(data?.issues || [], {
    placeholder: "搜索异常原因或会话 ID",
    text: (r) => [r.id, r.reason],
  });
  return (
    <>
      {error && <p role="alert">{error.message}</p>}
      <details className="hub-card" open={!!data?.issues.length}>
        <summary>
          同步异常与诊断{data && " · " + data.issues.length + " 项"}
        </summary>
        <p className="text-muted">
          重新同步会检查全部已接入来源，保留异常会话的已有索引。
        </p>
        <HostTask kind="sync" />
        {data && (
          <>
            {" "}
            {!!data.issues.length && issues.controls}
            {issues.active && !issues.matched.length && <p>暂无匹配异常</p>}
            {issues.page.map((r, i) => (
              <p key={i}>
                {r.id} · {r.reason}
              </p>
            ))}
            {issues.pager}
          </>
        )}
      </details>
    </>
  );
}

/** @function 提交本机时区每日计划，并区分已配置和实际加载状态
 * @param props 当前定时任务及保存入口
 * @return 时间选择和开关表单
 */
function Schedule(props: {
  schedule: Overview["schedule"];
  save: (operation: Operation) => void;
}) {
  const [time, setTime] = useState(props.schedule.time);
  const [enabled, setEnabled] = useState(props.schedule.enabled);
  return (
    <div className="schedule space-y-4">
      <div className="flex justify-between gap-3">
        <b>每日自动同步</b>
        <span className="text-muted">
          {enabled !== props.schedule.enabled || time !== props.schedule.time
            ? "计划未保存"
            : props.schedule.loaded
              ? "已加载 · " + props.schedule.time
              : props.schedule.enabled
                ? "配置未加载"
                : "已关闭"}
        </span>
      </div>
      <div className="flex items-start gap-2 flex-wrap">
        <button
          className="switch"
          type="button"
          role="switch"
          aria-label="启用每日同步"
          aria-checked={enabled}
          onClick={() => setEnabled(!enabled)}
        >
          <span />
        </button>
        <TimePicker time={time} disabled={!enabled} change={setTime} />
        <button
          className="act ml-auto"
          disabled={!time}
          onClick={() => props.save({ action: "schedule", enabled, time })}
        >
          保存计划
        </button>
      </div>
      <p className="text-xs text-muted">
        按本机时间运行。关闭后，命令行搜索仍会在查询前同步。
      </p>
    </div>
  );
}
/** *********************************** E 操作明细 **************************************** */
