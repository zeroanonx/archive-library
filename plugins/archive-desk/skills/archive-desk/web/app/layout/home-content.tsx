"use client";
import { useState, useEffect, useRef } from "react";
import { FiltersBar, Divider, initialFilters } from "./filters";
import { Highlight } from "./highlight";
import {
  useMutation,
  useQuery,
  useQueryClient,
  useIsFetching,
} from "@tanstack/react-query";
import {
  Archive,
  ArrowUpRight,
  Star,
  Pin,
  Library,
  Import,
  RefreshCw,
  Search,
  Folder,
  FolderOpen,
  ChevronLeft,
  Settings2,
  Trash2,
  ListChecks,
  Ellipsis,
  PanelLeft,
  MessagesSquare,
  GitBranch,
  Layers,
  X,
  Inbox,
} from "lucide-react";

import {
  clientOf,
  clientNames,
  manage,
  sessionTitle,
  read,
  type Session,
  type Library as Catalog,
} from "./archive";
import { Management, type Panel } from "./management";
import { ClientPicker, Tick, isBackdrop } from "./controls";
import { Reader } from "./reader";

/** *********************************** S 项目目录 **************************************** */
/**
 * @function 桌面目录与小屏抽屉共享项目选择，完整路径用于区分同名项目
 * @param props 已加载的项目分布、当前值与选择回调
 * @return 带路径搜索和会话计数的项目目录
 */
function Projects(props: {
  library?: Catalog;
  project: string;
  choose: (value: string) => void;
  open: (panel: Panel) => void;
}) {
  const { library, project, choose } = props;
  const [filter, setFilter] = useState("");
  const projects = library?.projects || [];
  const matches = projects.filter((p) =>
    p.path.toLowerCase().includes(filter.trim().toLowerCase())
  );
  return (
    <div className="directory flex h-full flex-col">
      <div className="flex items-center gap-3 px-5 py-5 text-ink">
        <span className="grid size-9 place-items-center rounded-xl bg-[#292929] text-white shadow-sm ring-1 ring-white/15">
          <Archive size={21} strokeWidth={2.3} />
        </span>
        <div className="min-w-0">
          <div className="font-semibold text-[17px] tracking-tight">
            Archive Desk
          </div>
          <div className="truncate text-xs text-muted">{library?.name}</div>
        </div>
      </div>
      <button
        className="folder mx-3"
        aria-current={!project}
        onClick={() => choose("")}
      >
        <Layers size={17} />
        全部会话
        <span className="ml-auto">
          {projects.reduce((sum, p) => sum + p.n, 0)}
        </span>
      </button>
      <div className="mt-6 mb-3 px-5 flex items-center gap-2 text-xs text-muted">
        项目目录<span>{projects.length}</span>
      </div>
      <label className="mx-3 mb-3 flex items-center gap-2 rounded-lg bg-surface px-3 py-2 focus-within:ring-1 ring-accent">
        <Search size={15} />
        <input
          className="min-w-0 flex-1"
          type="search"
          aria-label="筛选项目"
          placeholder="查找项目"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </label>
      <div className="projects min-h-0 flex-1 overflow-y-auto px-3">
        {matches.map(({ path, n }) => {
          const selected = project === "/" + path;
          const Icon = selected ? FolderOpen : Folder;
          return (
            <button
              key={path}
              title={path}
              className="folder w-full"
              aria-current={selected}
              onClick={() => choose("/" + path)}
            >
              <Icon size={16} />
              <span className="truncate">
                {path.split(/[\\/]/).pop() || "未指定项目"}
              </span>
              <span className="ml-auto">{n}</span>
            </button>
          );
        })}
        {!matches.length && filter && (
          <p className="px-3 py-4">没有匹配的项目</p>
        )}
      </div>
      <MoreActions name={library?.name} open={props.open} />
    </div>
  );
}

/**
 * @function 点击切换目录底部的管理菜单，抽屉收起时同步关闭
 * @param props 当前知识库名称和管理窗口入口
 * @return 管理操作与项目 GitHub 仓库入口
 */
function MoreActions(props: { name?: string; open: (panel: Panel) => void }) {
  const [expanded, setExpanded] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!expanded) return;
    const drawer = root.current?.closest("dialog");
    const controller = new AbortController();
    const { signal } = controller;
    drawer?.addEventListener("close", () => setExpanded(false), { signal });
    document.addEventListener(
      "pointerdown",
      (event) => {
        if (!root.current?.contains(event.target as Node)) setExpanded(false);
      },
      { signal }
    );
    // 优先关闭菜单，保留搜索词和项目抽屉。
    document.addEventListener(
      "keydown",
      (event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        if (root.current?.contains(document.activeElement))
          trigger.current?.focus();
        setExpanded(false);
      },
      { capture: true, signal }
    );
    return () => controller.abort();
  }, [expanded]);
  return (
    <div className="border-t border-line p-3">
      <div
        ref={root}
        className="relative"
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget)) setExpanded(false);
        }}
      >
        <button
          ref={trigger}
          className="folder more-trigger w-full justify-center font-medium"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          更多
        </button>
        {expanded && (
          <div className="absolute inset-x-0 bottom-full z-30 pb-2.5">
            <div className="more-list" role="group" aria-label="归档管理">
              <div
                className="truncate border-b border-line mx-2 px-1 pb-3 pt-2 mb-1.5 text-xs text-muted"
                title={props.name}
              >
                {props.name || "Archive Desk"}
              </div>
              {(
                [
                  ["collect", "选择收录", Import],
                  ["tools", "归档工具", Library],
                  ["trash", "回收站", Trash2],
                  ["sync", "同步管理", RefreshCw],
                  ["settings", "系统设置", Settings2],
                ] as const
              ).map(([key, label, Icon]) => (
                <button
                  key={key}
                  className="folder w-full"
                  onClick={() => {
                    setExpanded(false);
                    trigger.current?.focus();
                    props.open(key);
                  }}
                >
                  <Icon size={16} />
                  {label}
                </button>
              ))}
              <div className="mt-1 border-t border-line">
                <a
                  className="folder w-full gap-1.5 px-2 focus-visible:outline-accent"
                  href="https://github.com/zeroanonx/archive-library"
                  target="_blank"
                  rel="noopener noreferrer"
                  title="在 GitHub 仓库页面点击 Star 支持 Archive Desk"
                  onClick={() => {
                    setExpanded(false);
                    trigger.current?.focus();
                  }}
                >
                  <Star size={16} />
                  点个赞吧
                  <span className="ml-auto flex items-center gap-0.5">
                    GitHub
                    <ArrowUpRight size={13} />
                  </span>
                </a>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
/** *********************************** E 项目目录 **************************************** */

/** *********************************** S 归档工作区 **************************************** */
/** @function 以客户端、项目和全文关键词联合筛选，仅在主动选中会话时进入手机阅读视图 */
export function HomeContent() {
  const client = useQueryClient();
  const [panel, setPanel] = useState<Panel>();
  const [targets, setTargets] = useState<Session[]>([]);
  const [batch, setBatch] = useState(false);
  const [ids, setIds] = useState<string[]>([]);
  /** @function 只操作本次可见结果中明确勾选的会话
   * @param items 打开操作窗口时固定的目标及索引版本
   */
  function actions(items: Session[]) {
    setTargets(items);
    setPanel("actions");
  }

  const busy = useIsFetching();
  const [project, setProject] = useState("");
  const [keyword, setKeyword] = useState("");
  const [selected, setSelected] = useState("");
  const [reading, setReading] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const [input, setInput] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setKeyword(input.trim()), 250);
    return () => clearTimeout(timer);
  }, [input]);
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const [deferred, setDeferred] = useState(false);
  const shown =
    panel || (!deferred && library.data?.chooseClients ? "clients" : undefined);
  const sessions = useQuery({
    queryKey: ["sessions", keyword, project],
    queryFn: ({ signal }) =>
      read(
        "sessions",
        project ? { q: keyword, project: project.slice(1) } : { q: keyword },
        signal
      ),
  });
  const [source, setSource] = useState("");
  // 查询接口返回完整匹配集。来源计数按项目和关键词统计，切换来源不再请求正文。
  const [filters, setFilters] = useState(initialFilters);
  const all = sessions.data || [];
  const branches = Array.from(
    new Set(all.map((r) => r.branch || "").filter(Boolean))
  ).sort();
  const matches = all.filter((row) => {
    const day = row.archived?.slice(0, 10);
    return (
      (!filters.start || (day && day >= filters.start)) &&
      (!filters.end || (day && day <= filters.end)) &&
      (!filters.branch || row.branch === filters.branch) &&
      (!filters.starred || row.starred)
    );
  });
  const counts = new Map<string, number>();
  for (const row of matches) {
    const key = clientOf(row.id);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const rows = source
    ? matches.filter((row) => clientOf(row.id) === source)
    : matches;
  const chosen = rows.filter((row) => ids.includes(row.id));
  const active = rows.find((r) => r.id === selected) || rows[0];
  const mark = useMutation({
    mutationFn: manage,
    onSuccess: () => client.invalidateQueries({ queryKey: ["sessions"] }),
  });
  const error = library.error || sessions.error;
  // 快捷键不接管输入框、弹窗、组合键或正在进行的批量操作。
  useEffect(() => {
    const handle = (e: KeyboardEvent) => {
      if (
        e.metaKey ||
        e.ctrlKey ||
        e.altKey ||
        e.isComposing ||
        e.repeat ||
        document.querySelector("dialog[open]") ||
        batch
      )
        return;
      if (
        e.target instanceof HTMLElement &&
        e.target.closest("input,textarea,[contenteditable]")
      ) {
        if (e.key === "Escape" && e.target.id === "search") {
          setInput("");
          e.target.blur();
        }
        return;
      }
      const key = e.key.toLowerCase();
      if (key === "/") {
        e.preventDefault();
        setReading(false);
        requestAnimationFrame(() => document.getElementById("search")?.focus());
        return;
      }
      if (key === "escape") {
        setInput("");
        return;
      }
      if (!active) return;
      if (key === "j" || key === "k") {
        const next = rows[rows.indexOf(active) + (key === "j" ? 1 : -1)];
        if (next) {
          setSelected(next.id);
          requestAnimationFrame(() =>
            document
              .querySelector("nav .session[aria-current=true]")
              ?.scrollIntoView({ block: "nearest" })
          );
        }
      } else if ((key === "f" || key === "p") && !mark.isPending) {
        const field = key === "f" ? "starred" : "pinned";
        mark.mutate({
          action: "label",
          id: active.id,
          signature: active.signature,
          field,
          value: !active[field],
        });
      }
    };
    document.addEventListener("keydown", handle);
    return () => document.removeEventListener("keydown", handle);
  }, [active, rows, mark, batch]);
  const directory = (
    <Projects
      open={(key) => {
        drawer.current?.close();
        setPanel(key);
      }}
      library={library.data}
      project={project}
      choose={(value) => {
        setIds([]);
        setBatch(false);
        setProject(value);
        setSelected("");
        drawer.current?.close();
      }}
    />
  );
  return (
    <main className="desk flex h-dvh overflow-hidden">
      <aside className="hidden lg:block project-pane shrink-0">
        {directory}
      </aside>
      <Divider name="项目栏宽度" min={205} max={360} />
      <section
        className={
          "min-w-0 flex-col bg-surface border-r border-line max-md:w-full sessions-pane shrink-0 " +
          (reading ? "hidden md:flex" : "flex")
        }
      >
        <div className="px-5 pt-5 pb-3">
          <div className="flex items-center gap-2 mb-4">
            <button
              className="icon lg:hidden"
              aria-label="打开项目目录"
              onClick={() => drawer.current?.showModal()}
            >
              <PanelLeft size={19} />
            </button>
            {/* 原生模态层支持焦点约束，无需注入会被本地 CSP 拦截的样式。 */}
            <dialog
              ref={drawer}
              onClick={(e) => {
                if (isBackdrop(e)) drawer.current?.close();
              }}
              aria-label="项目目录"
              className="m-0 h-dvh max-h-none w-[min(85vw,310px)] backdrop:bg-black/35"
            >
              <button
                onClick={() => drawer.current?.close()}
                aria-label="关闭"
                className="absolute top-6 right-3 p-2 text-muted"
              >
                <X size={18} />
              </button>
              {directory}
            </dialog>
            <h2
              className="truncate text-lg font-semibold"
              title={project.slice(1)}
            >
              {project
                ? project.split(/[\\/]/).pop() || "未指定项目"
                : "归档会话"}
            </h2>
            <span
              id="count"
              className="shrink-0 text-xs text-muted tabular-nums"
            >
              {rows.length} 条
            </span>
            <button
              className="icon ml-auto"
              aria-pressed={batch}
              aria-label="批量选择"
              title="批量选择"
              onClick={() => {
                setBatch(!batch);
                setIds([]);
              }}
            >
              <ListChecks size={18} />
            </button>
            <button
              aria-label="刷新"
              title="刷新归档"
              className="icon"
              id="reload"
              onClick={() => client.invalidateQueries()}
            >
              <RefreshCw className={busy ? "animate-spin" : ""} size={16} />
            </button>
          </div>
          <label className="flex gap-2 items-center rounded-lg bg-soft ring-1 ring-line focus-within:ring-accent px-3 h-10 text-muted">
            <Search size={16} />
            <input
              id="search"
              className="min-w-0 flex-1 text-ink"
              type="search"
              aria-label="全文搜索"
              placeholder="搜索标题或正文"
              value={input}
              onChange={(e) => {
                setIds([]);
                setInput(e.target.value);
              }}
            />
          </label>
          <div className="flex gap-1 items-center">
            <div className="flex-1 min-w-0">
              <ClientPicker
                connected={library.data?.clients || []}
                value={source}
                counts={counts}
                total={matches.length}
                change={(next) => {
                  setIds([]);
                  setBatch(false);
                  setSelected("");
                  setSource(next);
                }}
              />
            </div>
            <FiltersBar
              value={filters}
              branches={branches}
              change={(v) => {
                setFilters(v);
                setSelected("");
                setIds([]);
                setBatch(false);
              }}
            />
          </div>
          {(filters.start ||
            filters.end ||
            filters.branch ||
            filters.starred) && (
            <button
              className="flex items-center text-xs text-accent bg-wash mt-1 px-2 py-1 rounded-md max-w-full"
              onClick={() => {
                setFilters(initialFilters);
                setIds([]);
                setBatch(false);
              }}
            >
              <span className="truncate">
                {[
                  filters.starred ? "收藏" : "",
                  filters.branch,
                  filters.start || filters.end
                    ? (filters.start || "不限") +
                      " 至 " +
                      (filters.end || "不限")
                    : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              <X size={14} />
            </button>
          )}
        </div>
        {batch && (
          <div className="flex px-4 gap-3 items-center pb-2">
            <button
              onClick={() =>
                setIds(
                  chosen.length === rows.length ? [] : rows.map((r) => r.id)
                )
              }
            >
              {chosen.length > 0 && chosen.length === rows.length
                ? "取消全选"
                : "全选"}
            </button>
            <button
              disabled={!chosen.length}
              className="act primary"
              onClick={() => actions(chosen)}
            >
              操作 {chosen.length} 项
            </button>
            <button
              className="ml-auto"
              onClick={() => {
                setBatch(false);
                setIds([]);
              }}
            >
              取消
            </button>
          </div>
        )}
        <nav
          key={JSON.stringify([project, keyword, source, filters])}
          aria-label="会话列表"
          className="flex-1 overflow-y-auto px-3 pb-5"
        >
          {rows.map((row, i) => {
            const date = row.archived?.slice(0, 10) || "日期未知";
            const title = row.alias || sessionTitle(row.title);
            return (
              <div key={row.id}>
                {(row.pinned !== rows[i - 1]?.pinned ||
                  (!row.pinned &&
                    date !== rows[i - 1]?.archived?.slice(0, 10))) && (
                  <div className="date-line">{row.pinned ? "置顶" : date}</div>
                )}
                <div
                  className="flex items-center gap-1 relative group"
                  onContextMenu={(e) => {
                    e.preventDefault();
                    actions([row]);
                  }}
                >
                  {batch && (
                    <Tick
                      name={"选择 " + title}
                      checked={ids.includes(row.id)}
                      change={(checked) =>
                        setIds(
                          checked
                            ? [...ids, row.id]
                            : ids.filter((id) => id !== row.id)
                        )
                      }
                    />
                  )}
                  <button
                    title={row.title || ""}
                    aria-current={active.id === row.id}
                    className="session min-w-0 pr-10"
                    onClick={() => {
                      setSelected(row.id);
                      setReading(true);
                    }}
                  >
                    <span className="line-clamp-2 text-sm font-normal break-all leading-[1.55]">
                      {!!row.pinned && (
                        <Pin className="inline mr-1 text-accent" size={14} />
                      )}
                      {!!row.starred && (
                        <Star
                          className="inline mr-1 text-accent"
                          fill="currentColor"
                          size={14}
                        />
                      )}
                      <Highlight text={title} keyword={keyword} />
                    </span>
                    {keyword && row.snippet && (
                      <span className="line-clamp-2 text-xs text-muted mt-1 break-all">
                        <Highlight text={row.snippet} keyword={keyword} />
                      </span>
                    )}
                    <span className="flex items-center gap-1.5 mt-2 text-xs text-muted">
                      <span className="truncate max-w-[48%] font-medium">
                        {clientNames.get(clientOf(row.id)) || clientOf(row.id)}
                      </span>
                      {project && row.branch ? (
                        <>
                          <GitBranch size={13} />
                          <span className="truncate" title={row.branch}>
                            {row.branch}
                          </span>
                        </>
                      ) : (
                        !project && (
                          <>
                            <MessagesSquare size={13} />
                            <span className="truncate">
                              {row.project?.split(/[\\/]/).pop() ||
                                "未指定项目"}
                            </span>
                          </>
                        )
                      )}
                      <time className="ml-auto tabular-nums">
                        {row.archived?.slice(11, 16)}
                      </time>
                    </span>
                  </button>
                  {!batch && (
                    <button
                      className="icon absolute top-2 right-1 md:opacity-60 group-hover:opacity-100 focus:opacity-100"
                      aria-label={"操作 " + title}
                      title="会话操作"
                      onClick={() => actions([row])}
                    >
                      <Ellipsis size={17} />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
          {!rows.length && !error && (
            <div className="text-center pt-14 text-muted">
              <Inbox className="mx-auto mb-3" />
              {sessions.isPending ? "正在查询…" : "没有匹配的会话"}
              {!sessions.isPending && source && (
                <button
                  className="block mx-auto mt-3 text-accent underline underline-offset-4"
                  onClick={() => {
                    setSource("");
                    setIds([]);
                    setBatch(false);
                  }}
                >
                  清除客户端筛选
                </button>
              )}
            </div>
          )}
        </nav>
      </section>
      <Divider name="会话栏宽度" min={270} max={520} />
      <article
        className={
          "min-w-0 flex-1 flex-col " + (reading ? "flex" : "hidden md:flex")
        }
      >
        <button
          className="md:hidden flex items-center gap-1 px-4 pt-4 text-accent"
          id="back"
          onClick={() => setReading(false)}
        >
          <ChevronLeft size={16} />
          会话列表
        </button>
        {active ? (
          <Reader
            key={JSON.stringify([active.id, keyword])}
            session={active}
            keyword={keyword}
          />
        ) : (
          <div className="m-auto text-muted text-center">
            <Inbox size={34} className="mx-auto mb-4 text-accent" />
            {sessions.isPending ? "正在查询…" : "尝试其他关键词或项目"}
          </div>
        )}
      </article>
      {shown && (
        <Management
          key={shown}
          switchPanel={(next) => {
            setDeferred(true);
            setPanel(next);
          }}
          panel={shown}
          locate={(id) => {
            setInput("");
            setKeyword("");
            setSource("");
            setProject("");
            setFilters(initialFilters);
            setSelected(id);
            setReading(true);
            setPanel(undefined);
            setBatch(false);
            setIds([]);
          }}
          rows={targets}
          library={library.data}
          clear={() => {
            setIds([]);
            setBatch(false);
            setTargets([]);
            setReading(false);
          }}
          close={() => {
            setDeferred(true);
            setPanel(undefined);
          }}
        />
      )}
      {mark.error && (
        <button role="alert" onClick={() => mark.reset()}>
          {mark.error.message} · 关闭
        </button>
      )}
      {error && <div role="alert">{error.message} · 点击刷新重试</div>}
    </main>
  );
}
/** *********************************** E 归档工作区 **************************************** */
