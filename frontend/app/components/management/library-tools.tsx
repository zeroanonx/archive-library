import { ProjectLabel } from "@/components/ui/project-label";
import {
  useFilteredList,
  sourceLabel,
  ListSelection,
} from "@/components/workspace/list-filters";
import { TaskProgress } from "@/components/ui/task-progress";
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
  Check,
} from "lucide-react";
import { clientNames, clientStates, readOnlyClients } from "@/constants";
import { clientOf, sessionTitle } from "@/utils";
import { read, download } from "@/api";
import { Options, SingleChoice } from "@/components/workspace/options";
import type { Operation, Session, Finding, Library } from "@/type";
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
          className="flex gap-2 order-last col-span-full"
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
      <div hidden={section !== "export"} className="order-last col-span-full">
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
    <div className="export-options">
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
        脱敏导出
      </button>
      <p className="text-xs text-muted">
        {mask
          ? "将屏蔽常见凭据，不含图片。"
          : "脱敏导出会屏蔽常见凭据并排除图片。"}
        {images && !mask && " 图片仅包含可用的本地原件。"}
      </p>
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
      {job.isPending && <TaskProgress label="正在生成文件" />}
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
  library: Library;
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

  const [ids, setIds] = useState<string[]>([]);
  const items = (data?.rows || []).filter((row) => row.dismissed === removed);
  const list = useFilteredList(
    items.filter((r) => clientOf(r.id) === source),
    {
      placeholder: "搜索项目、标题或 ID",
      projects: props.library,
      text: (r) => [
        r.title,
        r.project,
        r.id,
        props.library.names?.[r.project || ""],
        props.library.chineseNames?.[r.project || ""],
      ],
      fields: { 项目: (r) => r.project || "未指定项目" },
      onFilter: () => setIds([]),
    }
  );
  const visible = list.matched;
  // 刷新候选列表后只提交仍然可见的 ID，避免带入失效或隐藏的选择。
  const checked = new Set(ids);
  const targets = visible
    .filter((row) => checked.has(row.id))
    .map((row) => ({ ...row, alias: null, archived: null }));
  const selected = targets.map((row) => row.id);

  const enabled = props.automatic.includes(source);
  const counts = new Map<string, number>();
  for (const row of items) {
    const key = clientOf(row.id);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return (
    <>
      <section className="hub-card">
        <h2>收录来源与范围</h2>
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 grow basis-48 sm:max-w-60">
            <ClientPicker
              value={source}
              connected={clients.map(([key]) => key)}
              counts={counts}
              change={(key) => {
                setSource(key);
                list.reset();
              }}
            />
          </div>
          <div className="grow basis-36">
            <Options
              compact
              title="收录范围"
              options={["待收录", "已移除"]}
              value={[removed ? "已移除" : "待收录"]}
              change={(v) => {
                setRemoved(v[0] === "已移除");
                list.reset();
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
      </section>
      <HostTask kind="candidates" />
      {list.controls}
      {error ? (
        <p role="alert">{error.message}</p>
      ) : isPending ? (
        <TaskProgress label="正在扫描本机来源" />
      ) : (
        <>
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <ListSelection
              page={list.page}
              matched={visible}
              selected={selected}
              change={setIds}
            />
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
            {list.page.map((row) => (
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
                    <ProjectLabel path={row.project} library={props.library} />{" "}
                    · {row.id}
                  </div>
                </div>
              </div>
            ))}
            {!visible.length && <p>没有匹配的会话</p>}
          </div>
          {list.pager}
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
  library?: Library;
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
            <ProjectLabel path={row.project} library={props.library} />
            <span className="block">{row.project}</span>
          </span>
          <span className="block text-xs text-muted">{row.id}</span>
        </button>
      </div>
      <div className="flex gap-3 justify-end">
        <button
          className="text-muted hover:underline"
          onClick={() => prepare("trash", [row])}
        >
          移入回收站
        </button>
        <button
          className="text-critical hover:underline"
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
  const [exporting, setExporting] = useState(false);
  // 切换检查类型只清空旧结果，点击开始检查后才读取归档。
  const [target, setTarget] = useState("duplicates");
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
  const groups = useFilteredList(data?.groups || [], {
    placeholder: "搜索重复组内的会话、项目或 ID",
    text: (g) =>
      g.flatMap((r) => [
        r.id,
        r.alias,
        r.project,
        r.title,
        props.library?.chineseNames?.[r.project || ""],
      ]),
    fields: { 组内客户端: (g) => g.map(sourceLabel) },
    onFilter: () => setPicked([]),
  });
  const issues = useFilteredList(data?.issues || [], {
    placeholder: "搜索图片问题、标题或 ID",
    text: (r) => [r.id, r.title, r.alias, r.reason],
    fields: { 客户端: sourceLabel, 问题: (r) => r.reason },
    onFilter: () => setPicked([]),
  });
  const findings = kind === "duplicates" ? groups.matched.flat() : [];
  const invalid = issues.matched.flatMap(({ id, signature, token }) =>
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
    groups.reset();
    issues.reset();
    setPicked([]);
    if (next === kind) void refetch();
    else setKind(next);
  }
  return (
    <>
      <div className="tool-nav">
        <div className="hub-tabs" role="group" aria-label="归档工具">
          <button
            aria-pressed={!exporting}
            data-active={!exporting || undefined}
            onClick={() => setExporting(false)}
          >
            归档检查
          </button>
          <button
            aria-pressed={exporting}
            data-active={exporting || undefined}
            onClick={() => setExporting(true)}
          >
            全库导出
          </button>
        </div>
        {exporting ? (
          <a href="/workspace/storage">增量导出与设备迁移 ↗</a>
        ) : (
          <a href="/workspace/diagnostics">健康与敏感信息检查 ↗</a>
        )}
      </div>
      <section hidden={!exporting} className="hub-card">
        <h3>导出全部 Markdown</h3>
        <p className="text-muted">
          ZIP
          包含项目目录、会话正文、补丁和索引，不含回收站。文件为明文，请妥善保存。
        </p>
        <Exports />
      </section>
      <section hidden={exporting} className="space-y-4">
        <div className="hub-card">
          <div className="hub-row">
            <label className="flex items-center gap-2">
              检查项
              <SingleChoice
                title="检查项"
                disabled={isFetching}
                value={target}
                change={(next) => {
                  setTarget(next);
                  setKind("");
                  setPicked([]);
                }}
                options={[
                  { value: "duplicates", label: "重复归档" },
                  { value: "images", label: "失效图片" },
                ]}
              />
            </label>
            <button
              className="act primary"
              disabled={isFetching}
              onClick={() => scan(target)}
            >
              <ScanSearch />
              开始检查
            </button>
            {data && !isFetching && (
              <button className="act" onClick={() => scan(kind, true)}>
                全量重查
              </button>
            )}
          </div>
          <p className="text-muted">
            默认增量检查。
            {target === "duplicates"
              ? "只比较问答和补丁，不比较附件。"
              : "仅检查本机图片，跳过外部链接。"}
          </p>
        </div>
        {data && !isFetching && (
          <p className="text-muted">
            本次检查 {data.checked} 条 · 复用 {data.reused} 条
          </p>
        )}
        <div className="border-t border-line pt-3">
          <HostTask kind="duplicates" />
        </div>
        {isFetching && <TaskProgress label="正在检查归档" />}
        {error && <p role="alert">{error.message}</p>}
        {data &&
          !isFetching &&
          (kind === "duplicates" ? (
            <>
              {groups.controls}
              <p className="text-xs text-muted">
                按整组筛选，命中任意成员即展示整组。全选包含匹配组内的所有副本。
              </p>
            </>
          ) : (
            issues.controls
          ))}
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
                      groups.matched.flatMap((group) =>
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
              groups.matched.some((group) =>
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
                <p>发现 {groups.matched.length} 组相同文本</p>
                {groups.page.map((group, i) => (
                  <div key={i} className="rounded-xl bg-soft p-3">
                    <div className="flex justify-between items-center mb-2">
                      <b>
                        第 {data.groups.indexOf(group) + 1} 组 · {group.length}{" "}
                        条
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
                  发现 {issues.matched.length} 个问题，跳过 {data.skipped}{" "}
                  张外部图片
                </p>
                {issues.page.map(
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
        {data &&
          !isFetching &&
          (kind === "duplicates" ? groups.pager : issues.pager)}
      </section>
      <details className="hub-card">
        <summary>会话快捷键与分栏操作</summary>
        <p className="text-muted">
          / 聚焦搜索　J / K 下一个或上一个会话　F 收藏　P 置顶　Esc
          清空搜索或关闭弹窗
        </p>
        <p className="text-muted">
          拖动分栏边界调整宽度，双击恢复。聚焦边界后可用左右方向键调整。
        </p>
      </details>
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
  const clients = useFilteredList(keys, {
    placeholder: "搜索客户端",
    text: (key) => [key, clientNames.get(key)],
    fields: {
      接入状态: (key) => (data?.connected.includes(key) ? "已接入" : "未接入"),
    },
  });
  const allVisible = clients.matched.every((key) => selected.includes(key));
  return (
    <>
      <p className="text-muted">
        {data?.method === "ai"
          ? "已复用当前 AI 最近 10 分钟内的检测结果。"
          : "当前使用本机规则检测。"}
        这里只检查数据位置，收录时验证内容。
      </p>
      {!local && <HostTask kind="clients" />}
      {isFetching && <TaskProgress compact label="正在检测客户端" />}
      <div className="flex flex-wrap gap-3 justify-between items-center">
        <b>
          {isFetching ? "检测中…" : "发现 " + detected.length + " 个数据来源"}
        </b>
        <button
          className="act ml-auto"
          disabled={!clients.matched.length || isFetching}
          onClick={() =>
            setDraft(
              allVisible
                ? selected.filter((k) => !clients.matched.includes(k))
                : [...new Set([...selected, ...clients.matched])]
            )
          }
        >
          {clients.matched.length && allVisible ? "取消全选" : "全选筛选结果"}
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
      {clients.controls}
      {clients.active && !clients.matched.length && <p>暂无匹配客户端</p>}
      <div className="grid gap-2 sm:grid-cols-2">
        {clients.matched.map((key) => (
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
        <details className="hub-card">
          <summary>待确认的来源 · {hints.length + unknown.length}</summary>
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
        </details>
      )}
      {!keys.length && !isFetching && (
        <p>尚未检测到支持的本地数据。使用客户端创建会话后可重新检测。</p>
      )}
      <p className="text-muted">
        保存后会一次性收录新增来源的全部可读历史，包括未归档会话。后续自动收录和定时同步需单独开启。取消接入会停止同步并关闭该来源自动收录，保留已入库记录。
      </p>
      <div className="sticky bottom-0 bg-surface border-t border-line py-3 hub-row">
        {data && selected.some((key) => !data.connected.includes(key)) && (
          <span className="w-full text-xs text-muted">
            保存将收录新增来源的全部可读历史，包括未归档会话。
          </span>
        )}
        {data &&
          keys.some(
            (key) => selected.includes(key) !== data.connected.includes(key)
          ) && (
            <span role="status" className="text-accent">
              有未保存的更改
            </span>
          )}
        <button
          className="act primary ml-auto"
          disabled={!data || isFetching}
          onClick={() => props.save({ action: "clients", clients: selected })}
        >
          保存接入范围（{selected.length}）
        </button>
      </div>
    </>
  );
}
/** *********************************** E 客户端接入 **************************************** */
