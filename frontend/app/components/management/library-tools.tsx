import { HostTask } from "@/components/host-task";
import { ClientIcon } from "@/components/client-icon";
import { useState, useRef } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import {
  Pencil,
  ChevronDown,
  Star,
  Pin,
  Download,
  ScanSearch,
  Images,
  Check,
} from "lucide-react";
import { clientNames, clientStates, readOnlyClients } from "@/constants";
import { clientOf, sessionTitle } from "@/utils";
import { read, download } from "@/api";
import type { Operation, Session, Finding } from "@/type";
import { ClientPicker, Tick } from "@/components/ui/controls";

/** *********************************** S 会话整理 **************************************** */
/**
 * @function 对当前会话编辑本地标记，保留来源标题供恢复
 * @param props 操作窗口冻结的目标和受控提交入口
 * @return 名称、收藏、置顶和导出控件
 */
export function Organize(props: {
  row: Session;
  save: (change: Operation) => void;
}) {
  const { row, save } = props;
  const [section, setSection] = useState<"rename" | "export" | null>(null);
  const [alias, setAlias] = useState(row.alias || "");
  const base = { action: "label", id: row.id, signature: row.signature };
  return (
    <section className="session-commands">
      <button
        aria-expanded={section === "rename"}
        onClick={() => setSection(section === "rename" ? null : "rename")}
      >
        <Pencil />
        重命名
        <ChevronDown className="ml-auto" />
      </button>
      {section === "rename" && (
        <form
          className="flex gap-3 max-[480px]:flex-col px-3 py-2"
          onSubmit={(e) => {
            e.preventDefault();
            save({ ...base, field: "alias", value: alias });
          }}
        >
          <input
            className="field min-w-0 grow"
            autoFocus
            aria-label="自定义会话名称"
            value={alias}
            maxLength={120}
            onChange={(e) => setAlias(e.target.value)}
            placeholder="自定义名称，留空恢复原标题"
          />
          <button className="act primary" type="submit">
            保存名称
          </button>
        </form>
      )}
      <button
        aria-pressed={!!row.starred}
        onClick={() => save({ ...base, field: "starred", value: !row.starred })}
      >
        <Star size={16} fill={row.starred ? "currentColor" : "none"} />
        {row.starred ? "取消收藏" : "收藏"}
      </button>
      <button
        aria-pressed={!!row.pinned}
        onClick={() => save({ ...base, field: "pinned", value: !row.pinned })}
      >
        <Pin size={16} fill={row.pinned ? "currentColor" : "none"} />
        {row.pinned ? "取消置顶" : "置顶"}
      </button>
      <button
        aria-expanded={section === "export"}
        onClick={() => setSection(section === "export" ? null : "export")}
      >
        <Download />
        导出会话
        <ChevronDown className="ml-auto" />
      </button>
      <div hidden={section !== "export"} className="px-3 py-2">
        <Exports row={row} />
      </div>
    </section>
  );
}

/**
 * @function 单会话多格式下载，未给会话时显式导出完整活跃索引
 * @param props 可选的单条会话
 * @return 下载按钮与失败提示
 */
function Exports(props: { row?: Session }) {
  const [images, setImages] = useState(true);
  const [mask, setMask] = useState(false);
  const job = useMutation({
    mutationFn: (format: string) =>
      download(format, images && !mask, props.row, mask),
    retry: false,
  });
  return (
    <div className="space-y-2">
      <button
        type="button"
        role="checkbox"
        aria-checked={images && !mask}
        className="flex items-center gap-2 text-sm"
        disabled={job.isPending || mask}
        onClick={() => setImages(!images)}
      >
        <span className="tick" aria-checked={images && !mask}>
          {images && !mask && <Check size={13} />}
        </span>
        包含图片原件
      </button>
      <button
        type="button"
        role="checkbox"
        aria-checked={mask}
        className="flex items-center gap-2 text-sm"
        disabled={job.isPending}
        onClick={() => setMask(!mask)}
      >
        <span className="tick" aria-checked={mask}>
          {mask && <Check size={13} />}
        </span>
        脱敏导出（屏蔽常见凭据，不含图片）
      </button>
      {images && !mask && (
        <p className="text-xs text-muted">
          有可用图片时打包为 ZIP，跳过失效和外部图片。
        </p>
      )}
      <div className={props.row ? "format-options" : "flex"}>
        {(props.row ? ["md", "pdf", "json"] : ["zip"]).map((fmt) => (
          <button
            key={fmt}
            className={props.row ? "format-option" : "act primary"}
            disabled={job.isPending}
            onClick={() => job.mutate(fmt)}
          >
            {fmt === "zip" ? (
              <>
                <Download />
                导出全部 Markdown
              </>
            ) : (
              <>
                <span className="sr-only">导出 </span>
                {fmt === "md" ? "Markdown" : fmt.toUpperCase()}
              </>
            )}
          </button>
        ))}
      </div>
      {job.isPending && <p role="status">正在生成文件…</p>}
      {job.error && <p role="alert">{job.error.message}</p>}
    </div>
  );
}
/** *********************************** E 会话整理 **************************************** */

/** *********************************** S 来源与检查 **************************************** */
/**
 * @function 仅在打开收录面板后扫描来源元数据，全选仅覆盖当前客户端的匹配项
 * @param props 自动收录来源及提交入口
 * @return 客户端开关、候选筛选和逐条勾选
 */
export function Collect(props: {
  connected: string[];
  prepare: (action: "dismiss" | "purge", rows: Finding[]) => void;
  automatic: string[];
  save: (change: Operation) => void;
}) {
  const { data, error, isPending } = useQuery({
    queryKey: ["candidates"],
    queryFn: ({ signal }) => read("candidates", {}, signal),
  });
  const clients = [...clientNames].filter(
    ([key]) => key !== "codex" && props.connected.includes(key)
  );
  const [source, setSource] = useState(clients[0][0]);
  const [removed, setRemoved] = useState(false);
  const [term, setTerm] = useState("");
  const [ids, setIds] = useState<string[]>([]);
  const items = (data?.rows || []).filter((row) => row.dismissed === removed);
  const visible = items.filter(
    (row) =>
      clientOf(row.id) === source &&
      [row.title, row.project, row.id]
        .join(" ")
        .toLowerCase()
        .includes(term.trim().toLowerCase())
  );
  // 刷新候选列表后只提交仍然可见的 ID，避免带入失效或隐藏的选择。
  const checked = new Set(ids);
  const targets = visible
    .filter((row) => checked.has(row.id))
    .map((row) => ({ ...row, alias: null, archived: null }));
  const selected = targets.map((row) => row.id);
  const all = visible.length > 0 && selected.length === visible.length;
  const enabled = props.automatic.includes(source);
  const counts = new Map<string, number>();
  for (const row of items) {
    const key = clientOf(row.id);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return (
    <>
      <HostTask kind="candidates" />
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 grow basis-48 sm:max-w-60">
          <ClientPicker
            value={source}
            connected={clients.map(([key]) => key)}
            counts={counts}
            change={(key) => {
              setSource(key);
              setTerm("");
              setIds([]);
            }}
          />
        </div>
        {!removed && (
          <div className="flex gap-3 items-center ml-auto text-[13px]">
            <span title="同步时收录新会话和有新问答的旧会话，包含完整历史。关闭后已收录会话仍会同步。">
              自动收录
            </span>
            <button
              className="switch"
              role="switch"
              aria-label="自动收录当前客户端"
              aria-checked={enabled}
              onClick={() =>
                props.save({ action: "automatic", source, enabled: !enabled })
              }
            >
              <span />
            </button>
          </div>
        )}
      </div>
      <div className="flex gap-6 border-b border-line">
        {[false, true].map((v) => (
          <button
            className="border-b-2 border-transparent pb-2.5 text-muted aria-pressed:border-accent aria-pressed:text-accent aria-pressed:font-semibold"
            key={String(v)}
            aria-pressed={removed === v}
            onClick={() => {
              setRemoved(v);
              setTerm("");
              setIds([]);
            }}
          >
            {v ? "已移除" : "待收录"}
          </button>
        ))}
      </div>
      <div>
        <input
          className="field w-full"
          aria-label="查找候选会话"
          placeholder="搜索项目、标题或 ID"
          value={term}
          onChange={(e) => {
            setTerm(e.target.value);
            setIds([]);
          }}
        />
      </div>
      {error ? (
        <p role="alert">{error.message}</p>
      ) : isPending ? (
        <p>正在扫描本机来源…</p>
      ) : (
        <>
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <button
              className="text-accent text-[13px] font-medium hover:underline py-1"
              disabled={!visible.length}
              onClick={() => setIds(all ? [] : visible.map((row) => row.id))}
            >
              {all ? "取消全选" : term.trim() ? "全选搜索结果" : "全选"}
            </button>
            <span
              className="text-xs text-muted tabular-nums"
              aria-live="polite"
            >
              已选 {selected.length} / {visible.length} 条
              {!removed && selected.length > 500 ? " · 将自动分批收录" : ""}
            </span>
          </div>
          {!!data?.errors && <p>有 {data.errors} 个来源无法读取</p>}
          <div className="max-h-[55dvh] overflow-auto divide-y divide-line">
            {visible.map((row) => (
              <div key={row.id} className="flex gap-3 items-center py-3">
                <Tick
                  name={"收录 " + row.id}
                  checked={checked.has(row.id)}
                  change={(v) =>
                    setIds(
                      v ? [...ids, row.id] : ids.filter((id) => id !== row.id)
                    )
                  }
                />
                <div className="min-w-0">
                  <div className="truncate">
                    {row.title || row.project || row.id}
                  </div>
                  <div className="text-xs text-muted break-all">
                    {row.project} · {row.id}
                  </div>
                </div>
              </div>
            ))}
            {!visible.length && <p>没有匹配的会话</p>}
          </div>
          <p className="text-muted">
            {removed
              ? "移除的候选不会同步，恢复后可重新收录。"
              : "仅有标题或缺少正文的会话可能无法收录。"}
          </p>
          {!!selected.length && (
            <div className="flex flex-wrap gap-3 items-center border-t border-line pt-4">
              {!removed && (
                <div className="flex gap-4 flex-wrap">
                  <button
                    className="text-[13px] hover:underline min-h-10"
                    onClick={() => props.prepare("dismiss", targets)}
                  >
                    从候选移除
                  </button>
                  <button
                    className="text-critical text-[13px] hover:underline min-h-10"
                    disabled={readOnlyClients.has(source)}
                    onClick={() => props.prepare("purge", targets)}
                  >
                    永久删除来源
                  </button>
                </div>
              )}
              <button
                disabled={!selected.length}
                className="act primary ml-auto"
                onClick={() => {
                  props.save(
                    removed
                      ? {
                          action: "reinstate",
                          rows: targets.map(({ id, signature }) => ({
                            id,
                            signature,
                          })),
                        }
                      : { action: "collect", ids: selected }
                  );
                  setIds([]);
                }}
              >
                <Check />
                {removed ? "恢复" : "收录"} {selected.length} 条
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}

type CheckActions = {
  locate: (id: string) => void;
  prepare: (action: "trash" | "delete", items: Finding[]) => void;
};

/**
 * @function 区分同名检查结果，操作对象固定为当前整条会话
 * @param props 检测快照、定位及确认入口
 * @return 会话身份和两种移除操作
 */
function CheckRow(
  props: CheckActions & { row: Finding; checked: boolean; toggle: () => void }
) {
  const { row, locate, prepare } = props;
  return (
    <div className="border-t border-line py-3 space-y-2">
      <div className="flex gap-3 items-start">
        <Tick
          name={"选择会话 " + row.id}
          checked={props.checked}
          change={props.toggle}
        />
        <button
          className="block min-w-0 flex-1 text-left break-all hover:underline"
          onClick={() => locate(row.id)}
        >
          <span className="block text-accent font-medium">
            {row.alias || sessionTitle(row.title)}
          </span>
          <span className="block text-xs text-muted mt-1">
            {clientNames.get(clientOf(row.id)) || clientOf(row.id)} ·{" "}
            {row.archived?.slice(0, 19).replace("T", " ") || "时间未知"} ·{" "}
            {row.project || "未指定项目"}
          </span>
          <span className="block text-xs text-muted">{row.id}</span>
        </button>
      </div>
      <div className="flex gap-3 flex-wrap">
        <button className="act" onClick={() => prepare("trash", [row])}>
          移入回收站
        </button>
        <button
          className="act danger"
          disabled={readOnlyClients.has(clientOf(row.id))}
          onClick={() => prepare("delete", [row])}
        >
          永久删除含来源
        </button>
      </div>
    </div>
  );
}

/**
 * @function 显式触发只读检测，打开问题会话时由工作区清除原筛选
 * @param props 重复会话走原确认入口，图片只提交检测返回的失效项
 * @return 导出入口、检测结果和快捷键说明
 */
export function LibraryTools(
  props: CheckActions & { save: (op: Operation) => void }
) {
  const [kind, setKind] = useState("");
  const fullScan = useRef(false);
  const [picked, setPicked] = useState<string[]>([]);
  const { data, isFetching, error, refetch } = useQuery({
    queryKey: ["inspect", kind],
    enabled: !!kind,
    queryFn: ({ signal }) => {
      const full = fullScan.current;
      fullScan.current = false;
      return read("inspect", { kind, full: full ? "1" : "0" }, signal);
    },
  });
  // 图片检测没有会话删除入口，无法读取的来源仅作提示。
  const findings = kind === "duplicates" ? data?.groups.flat() || [] : [];
  const invalid = (data?.issues ?? []).flatMap(({ id, signature, token }) =>
    token ? [{ id, signature, token }] : []
  );
  const images = invalid.filter(({ token }) => picked.includes(token));
  const selected = new Set(picked);
  const targets = findings.filter((row) => selected.has(row.id));
  const all = targets.length === findings.length;
  /** @function 已全选的分组再次点击即取消该组，不影响其他分组
   * @param rows 本次切换的一条或一组检查结果
   */
  function toggle(rows: Finding[]) {
    const next = new Set(picked);
    const remove = rows.every((row) => next.has(row.id));
    for (const row of rows) {
      if (remove) next.delete(row.id);
      else next.add(row.id);
    }
    setPicked([...next]);
  }
  /** @function 检测范围或快照变化后清空旧选择
   * @param next 本次检查类型
   */
  function scan(next: string, full = false) {
    fullScan.current = full;
    setPicked([]);
    if (next === kind) void refetch();
    else setKind(next);
  }
  return (
    <>
      <a className="act" href="/workspace/storage">
        增量导出与设备迁移
      </a>
      <h3>全库导出</h3>
      <p className="text-muted">
        ZIP 包含项目目录、会话 Markdown
        和索引。导出全部已收录正文和补丁，不含回收站。文件为明文，请妥善保存。
      </p>
      <Exports />
      <section className="setting-group">
        <h3>归档检查</h3>
        <HostTask kind="duplicates" />
        <a className="act" href="/workspace/diagnostics">
          健康与敏感信息检查
        </a>
        <p className="text-muted">
          默认增量检查。重复检测只比较问答和补丁，不比较附件。图片检查仅访问本机。
        </p>
        <div className="flex gap-3 flex-wrap">
          <button
            className="act"
            disabled={isFetching}
            onClick={() => scan("duplicates")}
          >
            <ScanSearch />
            检测重复归档
          </button>
          <button
            className="act"
            disabled={isFetching}
            onClick={() => scan("images")}
          >
            <Images />
            检测失效图片
          </button>
        </div>
        {data && !isFetching && (
          <div className="hub-row">
            <span className="text-muted">
              本次检查 {data.checked} 条 · 复用 {data.reused} 条
            </span>
            <button
              type="button"
              className="text-accent"
              onClick={() => scan(kind, true)}
            >
              全量重查
            </button>
          </div>
        )}
        {isFetching && <p role="status">正在检查…</p>}
        {error && <p role="alert">{error.message}</p>}
        {kind === "images" && data && !isFetching && (
          <>
            <p className="text-muted">
              只删除归档中的失效图片引用，保留会话、正常图片和本地来源。无法检查的会话请先同步。
            </p>
            {invalid.length > 0 && (
              <div className="flex gap-3 flex-wrap items-center">
                <button
                  className="act"
                  onClick={() =>
                    setPicked(
                      images.length === invalid.length
                        ? []
                        : invalid.map((item) => item.token)
                    )
                  }
                >
                  {images.length === invalid.length ? "取消全选" : "全选"}
                </button>
                <button
                  disabled={!images.length}
                  className="act danger"
                  onClick={() =>
                    props.save({ action: "remove-images", images })
                  }
                >
                  删除失效图片（{images.length}）
                </button>
              </div>
            )}
          </>
        )}
        {findings.length > 0 && (
          <p className="text-critical">
            请核对时间、项目和 ID，保留需要的会话。永久删除会同时清理本地来源。
          </p>
        )}
        {data && !isFetching && findings.length > 0 && (
          <div className="space-y-2">
            <div className="flex gap-3 flex-wrap items-center">
              <button
                className="act"
                onClick={() => setPicked(all ? [] : findings.map((r) => r.id))}
              >
                {all ? "取消全选" : "全选"}
              </button>
              {kind === "duplicates" && (
                <button
                  className="act"
                  title="只勾选每组中较早归档的记录，时间相同时保留第一条"
                  onClick={() =>
                    setPicked(
                      data.groups.flatMap((group) =>
                        group.slice(1).map((row) => row.id)
                      )
                    )
                  }
                >
                  每组保留最新一条
                </button>
              )}
              <span
                className="text-muted text-xs tabular-nums"
                aria-live="polite"
              >
                已选 {targets.length} / {findings.length} 条会话
              </span>
            </div>
            {kind === "duplicates" &&
              data.groups.some((group) =>
                group.every((row) => selected.has(row.id))
              ) && (
                <p role="alert" className="text-critical">
                  有重复组已选中全部副本，继续操作将移除整组会话。
                </p>
              )}
            {targets.length > 0 && (
              <div className="flex gap-3 flex-wrap">
                <button
                  className="act"
                  onClick={() => props.prepare("trash", targets)}
                >
                  批量移入回收站
                </button>
                <button
                  className="act danger"
                  disabled={targets.some((row) =>
                    readOnlyClients.has(clientOf(row.id))
                  )}
                  onClick={() => props.prepare("delete", targets)}
                >
                  批量永久删除含来源
                </button>
              </div>
            )}
          </div>
        )}
        {data && !isFetching && (
          <div className="max-h-[60dvh] overflow-auto space-y-2">
            {kind === "duplicates" ? (
              <>
                <p>发现 {data.groups.length} 组相同文本</p>
                {data.groups.map((group, i) => (
                  <div key={i} className="rounded-xl bg-soft p-3">
                    <div className="flex justify-between items-center mb-2">
                      <b>
                        第 {i + 1} 组 · {group.length} 条
                      </b>
                      <button
                        className="text-accent text-xs py-1"
                        onClick={() => toggle(group)}
                      >
                        {group.every((row) => selected.has(row.id))
                          ? "取消本组全选"
                          : "全选本组"}
                      </button>
                    </div>
                    {group.map((row) => (
                      <CheckRow
                        key={row.id}
                        {...props}
                        row={row}
                        checked={selected.has(row.id)}
                        toggle={() => toggle([row])}
                      />
                    ))}
                  </div>
                ))}
              </>
            ) : (
              <>
                <p>
                  发现 {data.issues.length} 个问题，跳过 {data.skipped}{" "}
                  张外部图片
                </p>
                {data.issues.map(
                  ({ id, alias, title, line, token, reason }, i) => (
                    <div
                      key={token ?? i}
                      className="bg-soft rounded-xl p-3 flex items-start gap-3"
                    >
                      {token && (
                        <Tick
                          name={"选择图片 " + (i + 1)}
                          checked={picked.includes(token)}
                          change={(checked) =>
                            setPicked(
                              checked
                                ? [...picked, token]
                                : picked.filter((key) => key !== token)
                            )
                          }
                        />
                      )}
                      <button
                        className="break-all text-left hover:underline"
                        onClick={() => props.locate(id)}
                      >
                        <span className="block">
                          {alias || sessionTitle(title)}
                        </span>
                        <span className="text-muted text-xs">
                          {line ? "第 " + line + " 行 · " : ""}
                          {reason}
                        </span>
                      </button>
                    </div>
                  )
                )}
              </>
            )}
          </div>
        )}
      </section>
      <section className="setting-group">
        <h3>快捷键</h3>
        <p className="text-muted">
          / 聚焦搜索　J / K 下一个或上一个会话　F 收藏　P 置顶　Esc
          清空搜索或关闭弹窗
        </p>
        <p className="text-muted">
          拖动分栏边界调整宽度，双击恢复。聚焦边界后可用左右方向键调整。
        </p>
      </section>
    </>
  );
}
/** *********************************** E 来源与检查 **************************************** */

/** *********************************** S 客户端接入 **************************************** */
/**
 * @function 首次打开只检测数据位置，重新检测保留用户勾选，提交后才改变同步范围
 * @param props 复用工作区的写入与刷新逻辑
 * @return 可接入客户端和重新检测入口
 */
export function ClientSetup(props: { save: (op: Operation) => void }) {
  const [local, setLocal] = useState(false);
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ["clients", local],
    queryFn: ({ signal }) =>
      read("clients", local ? { mode: "local" } : {}, signal),
  });
  const [draft, setDraft] = useState<string[]>();
  const selected = draft ?? data?.connected ?? [];
  const detected = data?.detected || [];
  const states = data?.states ?? {};
  const unknown = data?.unknown ?? [];
  const hints = Object.entries(states).filter(
    ([key]) =>
      !detected.includes(key) &&
      !selected.includes(key) &&
      !data?.connected.includes(key)
  );
  const keys = Array.from(
    new Set([...detected, ...(data?.connected || []), ...selected])
  );
  return (
    <>
      <p className="text-muted">
        {data?.method === "ai"
          ? "已复用当前 AI 最近 10 分钟内的检测结果。"
          : "当前使用本机规则检测。"}
        这里只检查数据位置，收录时验证内容。
      </p>
      {!local && <HostTask kind="clients" />}
      <div className="flex flex-wrap gap-3 justify-between items-center">
        <b>
          {isFetching ? "检测中…" : "发现 " + detected.length + " 个数据来源"}
        </b>
        <button
          className="act ml-auto"
          disabled={!keys.length || isFetching}
          onClick={() => setDraft(selected.length === keys.length ? [] : keys)}
        >
          {keys.length && selected.length === keys.length ? "取消全选" : "全选"}
        </button>
        {data?.method === "ai" && (
          <button className="act" onClick={() => setLocal(true)}>
            仅本机检测
          </button>
        )}
        <button
          disabled={isFetching}
          className="act"
          onClick={() => (local ? setLocal(false) : refetch())}
        >
          重新检测
        </button>
      </div>
      {error && <p className="text-critical">{error.message}</p>}
      <div className="grid gap-2 sm:grid-cols-2">
        {keys.map((key) => (
          <button
            className="act justify-start flex-wrap h-auto text-left"
            key={key}
            role="checkbox"
            aria-checked={selected.includes(key)}
            onClick={() =>
              setDraft(
                selected.includes(key)
                  ? selected.filter((k) => k !== key)
                  : [...selected, key]
              )
            }
          >
            <span className="tick" aria-checked={selected.includes(key)}>
              {selected.includes(key) && <Check size={13} />}
            </span>
            <span className="flex min-w-0 flex-1 items-center gap-2">
              <ClientIcon source={key} />
              {clientNames.get(key) || key}
            </span>
            <span className="text-xs text-muted">
              {states[key]
                ? clientStates[states[key]]
                : detected.includes(key)
                  ? "已检测到"
                  : "未检测到"}
            </span>
          </button>
        ))}
      </div>
      {data && (hints.length > 0 || unknown.length > 0) && (
        <section className="setting-group">
          <h3>待确认的来源</h3>
          {hints.map(([key, state]) => (
            <div key={key} className="flex flex-wrap justify-between gap-2">
              <span className="flex items-center gap-2">
                <ClientIcon source={key} />
                {clientNames.get(key) || key}
              </span>
              <span className="text-muted">{clientStates[state]}</span>
            </div>
          ))}
          {unknown.map((name) => (
            <div key={name} className="break-all">
              {name} · 未知候选目录
            </div>
          ))}
          <p className="text-muted">
            仅有应用或目录不能确认有可读会话。可让 AI 协助适配导出的 JSON 或
            JSONL，确认前不会收录。
          </p>
        </section>
      )}
      {!keys.length && !isFetching && (
        <p>尚未检测到支持的本地数据。使用客户端创建会话后可重新检测。</p>
      )}
      <p className="text-muted">
        保存后会一次性收录新增来源的全部可读历史，包括未归档会话。后续自动收录和定时同步需单独开启。取消接入会停止同步并关闭该来源自动收录，保留已入库记录。
      </p>
      <button
        className="act primary"
        disabled={!data || isFetching}
        onClick={() => props.save({ action: "clients", clients: selected })}
      >
        保存接入范围（{selected.length}）
      </button>
    </>
  );
}
/** *********************************** E 客户端接入 **************************************** */
