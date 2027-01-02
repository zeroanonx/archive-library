"use client";
import { useToast } from "@/components/ui/toast";

import { clientNames } from "@/constants";
import { ProjectLabel } from "@/components/ui/project-label";
import { useState, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Search, ArrowRight, Bookmark, Copy } from "lucide-react";
import { read } from "@/api";
import { Highlight } from "@/components/ui/highlight";
import { TaskProgress } from "@/components/ui/task-progress";
import { HostTask } from "@/components/host-task";
import { Pagination } from "@/components/workspace/pagination";
import { SlidersHorizontal, ChevronDown, RotateCcw, Check } from "lucide-react";
import { Source } from "@/components/workspace/controls";
import { Options, SingleChoice } from "@/components/workspace/options";

import { useAction } from "@/hooks";
type Filters = Record<string, string>;
/** *********************************** S 查询与筛选 **************************************** */
/** @function 装载静态页面时等浏览器还原查询条件
 * @return 全局检索页
 */
export default function Explore() {
  return (
    <Suspense fallback={<TaskProgress label="正在加载检索" />}>
      <Results />
    </Suspense>
  );
}
/** @function 组合检索字段并在切换范围时清空选择，查询按条件和页码独立缓存
 * @return 带原文证据、关联入口与批量分类的检索结果
 */
function Results() {
  const params = useSearchParams();
  const [filters, setFilters] = useState<Filters>(() =>
    Object.fromEntries(params)
  );
  const [draft, setDraft] = useState(filters.q || "");
  const [advanced, setAdvanced] = useState(false);
  const [selected, select] = useState<string[]>([]);
  const notify = useToast();
  const [saved, setSaved] = useState<Filters[]>(() =>
    JSON.parse(sessionStorage.getItem("desk-saved") || "[]")
  );
  const [history, setHistory] = useState<Filters[]>(() =>
    JSON.parse(sessionStorage.getItem("desk-history") || "[]")
  );

  const action = useAction();
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  const [scope, setScope] = useState("filters");
  const facets = useQuery({
    queryKey: ["facets"],
    queryFn: ({ signal }) => read("facets", {}, signal),
  });
  const query = useQuery({
    queryKey: ["explore", filters],
    queryFn: ({ signal }) => read("explore", filters, signal),
    staleTime: 15000,
    gcTime: 60000,
  });
  const data = query.data;
  const rows = data?.rows || [];
  const skip = Number(filters.skip || 0);
  const chosen = rows.filter((r) => selected.includes(r.id));
  /** @function 切换条件或翻页时避免旧选择误用于新结果
   * @param next 新的完整检索条件
   */
  function apply(next: Filters) {
    setFilters(next);
    if (next.q !== filters.q || !Object.keys(next).length)
      setDraft(next.q || "");
    select([]);
    action.reset();
  }
  /** @function 搜索与收藏共用同一份未提交的正文条件
   * @param form 检索表单，包含关联的高级条件
   * @return 从第一页重新检索的筛选项
   */
  function currentFilters(form: HTMLFormElement): Filters {
    return {
      ...filters,
      ...(Object.fromEntries(new FormData(form)) as Filters),
      q: draft.trim(),
      skip: "0",
    };
  }
  /** @function 保存筛选快照，仅保存在当前浏览器标签页中
   * @param pin 是否加入常用条件
   * @param value 本次提交的条件
   */
  function remember(pin: boolean, value: Filters) {
    const list = [
      value,
      ...(pin ? saved : history).filter(
        (v) => JSON.stringify(v) !== JSON.stringify(value)
      ),
    ].slice(0, 12);
    sessionStorage.setItem(
      pin ? "desk-saved" : "desk-history",
      JSON.stringify(list)
    );
    if (pin) setSaved(list);
    else setHistory(list);
  }
  const f = facets.data;
  const choices: [string, string, string[], boolean?][] = [
    [
      "field",
      "命中字段",
      [
        "标题",
        "项目",
        "摘要",
        "关键词",
        "结论",
        "知识",
        "分类",
        "标签",
        "提问",
        "回答",
        "补丁",
        "文件",
        "接口",
        "符号",
        "错误",
        "工单",
        "链接",
        "提交",
        "附件",
        "图片文字",
      ],
    ],
    ["project", "项目", (f?.groups["项目"] || []).map(([path]) => path)],
    ...(["分类", "标签", "客户端", "分支"] as const).map(
      (name): [string, string, string[], boolean] => [
        { 分类: "category", 标签: "tag", 客户端: "source", 分支: "branch" }[
          name
        ],
        name,
        (f?.groups[name] || []).map((x) => x[0]),
        name !== "分支",
      ]
    ),
    ["kind", "知识类型", (f?.groups["知识类型"] || []).map(([name]) => name)],
    ["date", "时间类型", ["归档", "开始", "消息"]],
    [
      "status",
      "知识状态",
      [
        "未完成",
        "已完成",
        "已暂停",
        "当前有效",
        "待验证",
        "已废弃",
        "已被替代",
        "存在冲突",
        "仅供参考",
      ],
    ],
  ];
  const switches: Filters = {
    starred: "仅收藏",
    pinned: "仅置顶",
    group: "折叠相同摘录",
    boost: "收藏置顶优先",
    vector: "本地词项向量",
    semantic: "离线句向量（macOS，标题、摘要、知识、结论）",
    timeline: "时间顺序",
  };
  const names: Filters = {
    ...Object.fromEntries(choices.map(([key, title]) => [key, title])),
    ...switches,
    start: "开始日期",
    end: "结束日期",
    q: "关键词",
    must: "正文全部包含",
    anyOf: "正文至少包含一个",
    exclude: "正文排除",
    related: "关联会话",
  };
  const conditions = Object.entries(filters).filter(
    ([key, v]) => v && names[key]
  );
  return (
    <>
      <section className="space-y-3">
        <form
          id="knowledge-search"
          className="flex gap-2 items-center flex-wrap"
          onSubmit={(e) => {
            e.preventDefault();
            const next = currentFilters(e.currentTarget);
            apply(next);
            remember(false, next);
          }}
        >
          <input
            autoFocus
            className="field flex-1 min-w-0 max-sm:basis-full"
            aria-label="检索全部知识"
            type="search"
            maxLength={200}
            placeholder="搜索会话、要点、标签或文件"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="act primary">
            <Search />
            搜索
          </button>
          <button
            type="button"
            className="act"
            onClick={(e) => {
              e.currentTarget.form?.reset();
              apply({});
            }}
          >
            <RotateCcw />
            <span className="max-sm:sr-only">重置</span>
          </button>
          <button
            type="button"
            className="sm:ml-auto min-h-9 inline-flex items-center gap-1 text-xs text-muted hover:text-ink"
            aria-expanded={advanced}
            onClick={() => setAdvanced(!advanced)}
          >
            <SlidersHorizontal size={14} />
            {advanced ? "收起" : "高级筛选"}
            <ChevronDown size={14} className={advanced ? "rotate-180" : ""} />
          </button>
          <button
            type="button"
            className="inline-flex gap-1 items-center min-h-9 text-xs text-muted hover:text-ink"
            onClick={(e) => {
              if (e.currentTarget.form)
                remember(true, currentFilters(e.currentTarget.form));
              notify("已保存到当前标签页");
            }}
          >
            <Bookmark size={14} />
            保存条件
          </button>
        </form>
        <div
          className={
            advanced
              ? "grid gap-2 sm:grid-cols-2 lg:grid-cols-3"
              : "hidden sm:grid gap-2 sm:grid-cols-2 lg:grid-cols-3"
          }
        >
          {choices
            .slice(0, advanced ? undefined : 3)
            .map(([key, title, options, multiple]) => (
              <Options
                key={key}
                title={title}
                projects={
                  key === "project"
                    ? { names: f?.display, chineseNames: f?.names }
                    : undefined
                }
                options={options}
                multiple={multiple}
                value={filters[key]?.split("|").filter(Boolean) || []}
                change={(v) =>
                  apply({ ...filters, [key]: v.join("|"), skip: "0" })
                }
              />
            ))}
        </div>
        <div hidden={!advanced}>
          <p>在同一会话的正文中匹配，多词用 | 分隔，可跨消息。</p>
          <div className="hub-row">
            {["must", "anyOf", "exclude"].map((key) => (
              <input
                className="field"
                type="text"
                maxLength={200}
                key={key + (filters[key] || "")}
                form="knowledge-search"
                name={key}
                aria-label={names[key]}
                placeholder={names[key]}
                defaultValue={filters[key] || ""}
              />
            ))}
          </div>
        </div>
        {advanced && (
          <>
            <div className="flex flex-wrap items-center gap-3">
              {["start", "end"].map((k, i) => (
                <label
                  key={k}
                  className="flex flex-1 items-center gap-2 text-xs text-muted whitespace-nowrap"
                >
                  {i ? "结束" : "开始"}日期
                  <input
                    className="field flex-1 min-w-0"
                    type="date"
                    value={filters[k] || ""}
                    onChange={(e) =>
                      apply({ ...filters, [k]: e.target.value, skip: "0" })
                    }
                  />
                </label>
              ))}
            </div>
            <div className="flex flex-wrap gap-x-5 gap-y-3 py-1">
              {Object.entries(switches).map(([k, label]) => (
                <button
                  key={k}
                  className="group inline-flex gap-2 items-center text-xs"
                  aria-pressed={filters[k] === "1"}
                  onClick={() =>
                    apply({
                      ...filters,
                      [k]: filters[k] === "1" ? "" : "1",
                      skip: "0",
                    })
                  }
                >
                  <span className="size-4 rounded border border-line grid place-items-center group-aria-pressed:bg-accent group-aria-pressed:text-on-accent">
                    {filters[k] === "1" && <Check size={12} />}
                  </span>
                  {label}
                </button>
              ))}
            </div>
          </>
        )}
        <div className="flex flex-wrap items-center gap-2 empty:hidden text-xs text-muted">
          {conditions.map(([k, v]) => (
            <button
              className="hub-pill max-w-full truncate"
              key={k}
              onClick={() => apply({ ...filters, [k]: "", skip: "0" })}
            >
              <span className="truncate">
                {names[k]}
                {switches[k] ? "" : " · " + v}
              </span>{" "}
              ×
            </button>
          ))}
          {[saved, history].map(
            (list, i) =>
              list.length > 0 && (
                <details key={i} className="open:w-full">
                  <summary className="cursor-pointer">
                    {i ? "最近搜索" : "常用条件"} · {list.length}
                  </summary>
                  <div className="hub-row pt-2">
                    {list.map((item, j) => (
                      <button
                        className="hub-pill text-left wrap-anywhere"
                        key={j}
                        onClick={() => {
                          apply(item);
                          setDraft(item.q || "");
                        }}
                      >
                        {Object.entries(item)
                          .filter(([k, v]) => names[k] && v)
                          .map(([k, v]) => switches[k] || names[k] + " · " + v)
                          .join(" / ") || "全部"}
                      </button>
                    ))}
                    <button
                      onClick={() => {
                        sessionStorage.removeItem(
                          i ? "desk-history" : "desk-saved"
                        );
                        if (i) setHistory([]);
                        else setSaved([]);
                      }}
                    >
                      清除
                    </button>
                  </div>
                </details>
              )
          )}
        </div>
      </section>
      <details className="hub-card">
        <summary>动态集合 · {library.data?.searches?.length || 0}</summary>
        <form
          className="hub-row"
          onSubmit={(e) => {
            e.preventDefault();
            const name = String(
              new FormData(e.currentTarget).get("name")
            ).trim();
            if (
              library.data?.searches?.some((s) => s.name === name) &&
              !confirm("覆盖同名集合的筛选条件？")
            )
              return;
            action.mutate({
              action: "search_filter",
              name,
              filters: { ...filters, skip: "0" },
            });
          }}
        >
          <input
            className="field"
            name="name"
            placeholder="集合名称"
            maxLength={100}
            required
          />
          <button className="act" disabled={action.isPending}>
            保存已应用条件到本库
          </button>
        </form>
        {library.error && <p role="alert">{library.error.message}</p>}
        {library.data?.searches?.map((item) => (
          <div key={item.name} className="hub-row">
            <button
              className="hub-action"
              onClick={() => {
                apply(item.filters);
                setDraft(item.filters.q || "");
              }}
            >
              {item.name}
            </button>
            <button
              className="act"
              disabled={action.isPending}
              onClick={() =>
                action.mutate({
                  action: "search_filter",
                  mode: "remove",
                  name: item.name,
                })
              }
            >
              移除集合
            </button>
          </div>
        ))}
      </details>
      {(query.isFetching || action.isPending) && (
        <TaskProgress label={action.isPending ? "正在保存" : "正在检索"} />
      )}
      {(query.error || facets.error || action.error) && (
        <p role="alert">
          {(query.error || facets.error || action.error)?.message}
        </p>
      )}
      {f && f.total > f.indexed && (
        <a
          className="text-accent underline"
          href="/workspace/diagnostics#index"
        >
          还有 {f.total - f.indexed} 条会话未建字段索引，前往更新
        </a>
      )}
      <details className="hub-card">
        <summary>向知识库提问</summary>
        <label className="hub-row">
          提问范围
          <SingleChoice
            title="提问范围"
            value={scope}
            change={setScope}
            options={[
              {
                value: "filters",
                label: `当前条件下的会话（${data?.total || 0}）`,
              },
              { value: "chosen", label: `所选会话（${chosen.length}）` },
              { value: "all", label: "全库" },
            ]}
          />
        </label>
        <p className="text-muted">
          创建任务后，AI 按指定范围取证。全库可包含独立知识。
        </p>
        <HostTask
          kind="ask"
          completed={
            scope === "chosen"
              ? !chosen.length
              : scope === "filters" && !data?.total
          }
          questionScope={
            scope === "all"
              ? undefined
              : scope === "chosen"
                ? { ids: chosen.map((r) => r.id) }
                : { filters: Object.fromEntries(conditions) }
          }
        />
      </details>
      {!!data?.cardTotal && (
        <section className="hub-card">
          <h2>独立条目 · {data.cardTotal}</h2>
          {data.cards.map((c) => (
            <details key={c.key}>
              <summary>
                {c.title} · {c.kind} · {c.status} {c.expired ? "· 已过期" : ""}
              </summary>
              <p className="whitespace-pre-wrap">{c.body}</p>
              <a
                className="underline"
                href={
                  "/workspace/notebook?" + new URLSearchParams({ kind: c.kind })
                }
              >
                管理同类条目
              </a>
            </details>
          ))}
        </section>
      )}
      <div className="hub-row">
        <strong>{data?.total ?? 0} 条会话</strong>
        <button
          className="act"
          disabled={!rows.length}
          onClick={() =>
            select(chosen.length === rows.length ? [] : rows.map((r) => r.id))
          }
        >
          {chosen.length === rows.length && rows.length
            ? "取消全选"
            : "全选本页"}
        </button>
        <button
          className="act"
          disabled={!chosen.length}
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(
                "所选证据（会话 ID、原文行号、摘录）\n" +
                  chosen
                    .map((r) => r.id + " " + (r.line || "") + " " + r.snippet)
                    .join("\n")
              );
              notify("已复制所选证据");
            } catch {
              notify("复制失败，请检查剪贴板权限", "error");
            }
          }}
        >
          <Copy size={14} />
          复制证据 {chosen.length || ""}
        </button>
        {chosen.length > 0 && (
          <a
            className="act"
            onClick={() =>
              sessionStorage.setItem(
                "desk-evidence",
                JSON.stringify({
                  ids: chosen.map((r) => r.id).join("\n"),
                  evidence: chosen
                    .filter((r) => r.line)
                    .map(({ id, line, signature }) => ({
                      id,
                      line,
                      signature,
                    })),
                })
              )
            }
            href={
              "/workspace/notebook?" +
              new URLSearchParams({
                ids: chosen.map((r) => r.id).join("\n"),
                draft: "1",
              })
            }
          >
            建立专题
          </a>
        )}
      </div>
      {chosen.length > 0 && (
        <details className="hub-card">
          <summary>交给 AI · 专题、偏好、分类与图片识别</summary>
          <p className="text-muted">
            只处理勾选的会话。图片可能含有个人信息，请确认可以发送给所用模型。
          </p>
          {(["topic", "memory", "taxonomy", "ocr"] as const).map((k) => (
            <HostTask key={k} kind={k} rows={chosen} />
          ))}
        </details>
      )}
      {chosen.length > 0 && (
        <form
          className="hub-card"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            const category = String(form.get("category")).trim();
            const tags = String(form.get("tags"))
              .split(/[,，]/)
              .map((v) => v.trim())
              .filter(Boolean);
            action.mutate(
              {
                action: "classify",
                rows: chosen.map(({ id, signature }) => ({ id, signature })),
                category,
                tags: tags.length ? tags : undefined,
                unlock: form.get("unlock") === "on",
              },
              { onSuccess: () => select([]) }
            );
          }}
        >
          <p>已选 {chosen.length} 条。填写的字段会替换并锁定，留空保留原值。</p>
          <div className="hub-row">
            <input
              className="field min-w-0"
              name="category"
              placeholder="新分类"
            />
            <input
              className="field min-w-0"
              name="tags"
              placeholder="标签，逗号分隔"
            />
            <label>
              <input type="checkbox" name="unlock" /> 解除锁定并恢复原值
            </label>
            <button disabled={action.isPending} className="act primary">
              应用到所选
            </button>
          </div>
        </form>
      )}

      {data && !rows.length && !data.cardTotal && (
        <p className="hub-empty">没有匹配结果，请尝试调整筛选条件。</p>
      )}
      <div className="hub-list">
        {rows.map((r) => (
          <div key={r.id} className="space-y-2">
            <div className="hub-row">
              <label className="flex flex-1 gap-2 items-start min-w-0 text-[15px] leading-6 font-semibold cursor-pointer">
                <input
                  className="mt-1 size-4 shrink-0 accent-accent"
                  type="checkbox"
                  checked={selected.includes(r.id)}
                  onChange={(e) =>
                    select(
                      e.target.checked
                        ? [...selected, r.id]
                        : selected.filter((id) => id !== r.id)
                    )
                  }
                />
                {r.alias || r.aiTitle || r.title || r.id}
              </label>
              <Source id={r.id} line={r.line} />
            </div>
            <div className="entry-meta">
              <ProjectLabel
                path={r.project}
                chinese={r.chineseName}
                display={r.display}
              />
              <span>{clientNames.get(r.source) || r.source}</span>
              <time>{r.archived}</time>
              {r.branch && <span>{r.branch}</span>}
              {r.staleEvidence && <span>关联知识的原文已变化，请复核</span>}
              {r.line && <span>L{r.line}</span>}
            </div>
            <p className="text-sm whitespace-pre-wrap">
              <Highlight text={r.snippet || ""} keyword={filters.q || ""} />
            </p>
            <div className="hub-row">
              {[r.category, ...r.tags].filter(Boolean).map((v, i) => (
                <button
                  className="hub-pill"
                  key={v + i}
                  onClick={() =>
                    apply({
                      ...filters,
                      [i ? "tag" : "category"]: v,
                      skip: "0",
                    })
                  }
                >
                  {v}
                </button>
              ))}
              <span className="text-muted text-xs">
                命中 {r.matches.join("、") || r.field} {r.shared.join(" · ")}
              </span>
              <button
                className="ml-auto flex items-center gap-1 text-xs"
                onClick={() => apply({ related: r.id })}
              >
                相关会话
                <ArrowRight size={13} />
              </button>
            </div>
            {r.also && (
              <details>
                <summary>相同摘录 · 另有 {r.also.length} 个来源</summary>
                {r.also.map((v) => (
                  <div className="hub-row text-xs" key={v.id}>
                    {v.source} ·{" "}
                    <ProjectLabel
                      path={v.project}
                      library={{ names: f?.display, chineseNames: f?.names }}
                    />
                    <Source id={v.id} line={v.line} />
                  </div>
                ))}
              </details>
            )}
            <details className="text-xs text-muted">
              <summary>来源与标识</summary>
              {r.project} · {r.id}
            </details>
          </div>
        ))}
      </div>
      {data && (
        <Pagination
          total={Math.max(data.total, data.cardTotal)}
          skip={skip}
          size={Number(filters.limit || 20)}
          change={(next, size) =>
            apply({ ...filters, skip: String(next), limit: String(size) })
          }
        />
      )}
    </>
  );
}
/** *********************************** E 查询与筛选 **************************************** */
