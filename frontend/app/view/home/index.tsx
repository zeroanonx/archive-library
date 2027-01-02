"use client";
import { useToast } from "@/components/ui/toast";

import { ProjectLabel } from "@/components/ui/project-label";
import { TaskProgress } from "@/components/ui/task-progress";
import { projectName } from "@/utils";
import { useState, useEffect, useRef } from "react";
import {
  FiltersBar,
  Divider,
  initialFilters,
} from "@/view/home/components/filters";
import { Highlight } from "@/components/ui/highlight";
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
  RefreshCw,
  Search,
  Folder,
  FolderOpen,
  ChevronLeft,
  ListChecks,
  ListTodo,
  Ellipsis,
  PanelLeft,
  GitBranch,
  Layers,
  X,
  Inbox,
} from "lucide-react";

import { clientOf, sessionTitle } from "@/utils";
import { clientNames } from "@/constants";
import { manage, read } from "@/api";
import type { Session, Library as Catalog } from "@/type";
import { Management } from "@/components/management/management";
import { ClientPicker, Tick, isBackdrop } from "@/components/ui/controls";
import { Reader } from "@/view/home/components/reader";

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
}) {
  const { library, project, choose } = props;
  const [filter, setFilter] = useState("");
  // 仅在首页合并个人资料，保留项目管理和检索使用的真实路径与完整数量。
  const paths = library?.projects || [];
  const personal = paths.reduce((sum, p) => sum + p.personal, 0);
  const projects = paths
    .map((p) => ({ path: p.path, n: p.n - p.personal }))
    .filter((p) => p.n > 0)
    .sort((a, b) => b.n - a.n);
  const showPersonal = personal > 0 && "个人库".includes(filter.trim());
  const matches = projects.filter((p) =>
    [
      p.path,
      projectName(p.path, library?.names),
      library?.chineseNames?.[p.path],
    ]
      .join(" ")
      .toLowerCase()
      .includes(filter.trim().toLowerCase())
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
          {paths.reduce((sum, p) => sum + p.n, 0)}
        </span>
      </button>
      <div className="mt-4 mb-2 px-5 flex items-center gap-2 text-xs text-muted">
        项目目录<span>{projects.length + Number(personal > 0)}</span>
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
        {showPersonal && (
          <button
            className="folder w-full"
            aria-current={project === "personal"}
            onClick={() => choose("personal")}
          >
            <Library size={16} />
            个人库<span className="ml-auto">{personal}</span>
          </button>
        )}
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
              <ProjectLabel path={path} library={library} />
              <span className="ml-auto">{n}</span>
            </button>
          );
        })}
        {!showPersonal && !matches.length && filter && (
          <p className="px-3 py-4">没有匹配的项目</p>
        )}
      </div>
      <div className="border-t border-line p-3">
        <a href="/workspace/knowledge" className="knowledge-link">
          <Library size={17} />
          知识中心
          <ArrowUpRight className="ml-auto" size={15} />
        </a>
      </div>
    </div>
  );
}

/** *********************************** E 项目目录 **************************************** */

/** *********************************** S 归档工作区 **************************************** */
/** @function 以客户端、项目和全文关键词联合筛选，仅在主动选中会话时进入手机阅读视图 */
export default function Home() {
  const client = useQueryClient();
  const [targets, setTargets] = useState<Session[]>([]);
  const [batch, setBatch] = useState(false);
  const [ids, setIds] = useState<string[]>([]);
  /** @function 只操作本次可见结果中明确勾选的会话
   * @param items 打开操作窗口时固定的目标及索引版本
   */
  function actions(items: Session[]) {
    setTargets(items);
  }

  const busy = useIsFetching();
  const [project, setProject] = useState("");
  const [keyword, setKeyword] = useState("");
  const [selected, setSelected] = useState("");
  const [reading, setReading] = useState(false);
  // 从知识中心回到原会话，凭证和目标都不写入 URL。
  useEffect(() => {
    const target = sessionStorage.getItem("archive-target");
    if (!target) return;
    sessionStorage.removeItem("archive-target");
    const frame = requestAnimationFrame(() => {
      setSelected(target);
      setReading(true);
    });
    return () => {
      cancelAnimationFrame(frame);
    };
  }, []);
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
  const sessions = useQuery({
    queryKey: ["sessions", keyword, project],
    queryFn: ({ signal }) =>
      read(
        "sessions",
        project === "personal"
          ? { q: keyword, group: "personal" }
          : project
            ? { q: keyword, group: "project", project: project.slice(1) }
            : { q: keyword },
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
  const filtered = !!(
    keyword ||
    project ||
    source ||
    filters.branch ||
    filters.starred ||
    filters.start ||
    filters.end
  );
  const chosen = rows.filter((row) => ids.includes(row.id));
  const active = rows.find((r) => r.id === selected) || rows[0];
  const notify = useToast();
  const mark = useMutation({
    mutationFn: manage,
    onSuccess: (_, change) => {
      notify(
        (change.value ? "已" : "已取消") +
          (change.field === "starred" ? "收藏" : "置顶")
      );
      return client.invalidateQueries({ queryKey: ["sessions"] });
    },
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
        <div className="relative px-4 pt-5 pb-2 border-b border-line">
          {(busy > 0 || mark.isPending) && (
            <div className="absolute inset-x-4 bottom-0">
              <TaskProgress
                compact
                label={mark.isPending ? "正在保存会话标记" : "正在刷新会话"}
              />
            </div>
          )}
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
              className="m-0 h-dvh max-h-none w-[min(88vw,320px)] rounded-r-2xl shadow-xl backdrop:bg-black/35"
            >
              <button
                onClick={() => drawer.current?.close()}
                aria-label="关闭"
                className="icon absolute top-5 right-3"
              >
                <X size={18} />
              </button>
              {directory}
            </dialog>
            <h2
              className="truncate text-lg font-semibold"
              title={project === "personal" ? "个人库" : project.slice(1)}
            >
              {keyword ? (
                "搜索结果"
              ) : project === "personal" ? (
                "个人库"
              ) : project ? (
                <ProjectLabel path={project.slice(1)} library={library.data} />
              ) : (
                "全部会话"
              )}
            </h2>
            <span
              id="count"
              className="shrink-0 text-xs text-muted tabular-nums"
            >
              {rows.length} 条
            </span>
            <a
              href="/workspace/jobs"
              className="icon ml-auto"
              data-task-center
              aria-label="AI 领取任务"
              title="AI 领取任务"
            >
              <ListTodo size={17} />
            </a>
            <button
              className="icon"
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
              placeholder="搜索会话标题或正文"
              value={input}
              onChange={(e) => {
                setIds([]);
                setInput(e.target.value);
              }}
            />
            {!input && (
              <kbd className="hidden md:block rounded border border-line bg-surface px-1.5 text-xs">
                /
              </kbd>
            )}
          </label>
          {library.data?.chooseClients && (
            <a
              href="/workspace/clients"
              className="mt-3 flex items-center gap-2 rounded-lg bg-wash p-3 text-accent text-sm"
            >
              选择要接入的客户端
              <ArrowUpRight size={15} className="ml-auto" />
            </a>
          )}
          <div className="mt-1 flex gap-1 items-center">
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
          <div className="flex px-4 gap-3 items-center py-2 border-b border-line bg-soft">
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
            const title =
              row.alias || row.aiTitle || sessionTitle(row.title, !keyword);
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
                    className="session min-w-0 pr-3.5 py-2"
                    onClick={() => {
                      setSelected(row.id);
                      setReading(true);
                    }}
                  >
                    <span className="line-clamp-2 pr-7 text-sm font-medium wrap-anywhere leading-[1.5]">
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
                    <span className="flex items-center gap-2 mt-1 text-xs leading-5 text-muted">
                      <span className="truncate max-w-[40%] shrink-0">
                        {row.personal
                          ? "个人库"
                          : clientNames.get(clientOf(row.id)) ||
                            clientOf(row.id)}
                      </span>
                      {project && row.branch ? (
                        <>
                          <GitBranch size={13} />
                          <span className="truncate" title={row.branch}>
                            {row.branch}
                          </span>
                        </>
                      ) : (
                        !project &&
                        !row.personal && (
                          <>
                            <span aria-hidden>·</span>
                            <ProjectLabel
                              layout="compact"
                              path={row.project}
                              library={library.data}
                            />
                          </>
                        )
                      )}
                      <time className="ml-auto shrink-0 tabular-nums">
                        {row.archived?.slice(11, 16)}
                      </time>
                    </span>
                  </button>
                  {!batch && (
                    <button
                      className="icon absolute top-1.5 right-1 md:opacity-0 group-hover:opacity-100 group-focus-within:opacity-100"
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
              {sessions.isPending
                ? "正在查询…"
                : filtered
                  ? "没有匹配的会话"
                  : "还没有归档会话"}
              {!sessions.isPending &&
                !filtered &&
                !library.data?.chooseClients && (
                  <a
                    href="/workspace/knowledge"
                    className="block mt-3 text-accent underline underline-offset-4"
                  >
                    前往知识中心
                  </a>
                )}
              {!sessions.isPending && filtered && (
                <button
                  className="block mx-auto mt-3 text-accent underline underline-offset-4"
                  onClick={() => {
                    setInput("");
                    setKeyword("");
                    setProject("");
                    setSource("");
                    setFilters(initialFilters);
                    setSelected("");
                    setIds([]);
                    setBatch(false);
                  }}
                >
                  清除全部筛选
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
            key={JSON.stringify([active.id, active.signature, keyword])}
            names={library.data?.names}
            chineseNames={library.data?.chineseNames}
            session={active}
            keyword={keyword}
          />
        ) : (
          <div className="m-auto text-muted text-center">
            <Inbox size={34} className="mx-auto mb-4 text-accent" />
            {sessions.isPending
              ? null
              : filtered
                ? "尝试其他关键词或项目"
                : "收录会话后，可在这里阅读原文"}
          </div>
        )}
      </article>
      {!!targets.length && (
        <Management
          panel="actions"
          rows={targets}
          library={library.data}
          clear={() => {
            setIds([]);
            setBatch(false);
            setReading(false);
          }}
          close={() => setTargets([])}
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
