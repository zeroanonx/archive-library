"use client";
import { useState } from "react";
import { RotateCcw, Search } from "lucide-react";
import type { Library } from "@/type";
import { Options } from "./options";
import { Pagination } from "./pagination";
import { clientNames } from "@/constants";
import { clientOf } from "@/utils";

/** @function 用客户端显示名筛选，未登记的来源保留原标识
 * @param row 带客户端前缀的归档
 * @return 客户端名称
 */
export function sourceLabel(row: { id: string }) {
  const key = clientOf(row.id);
  return clientNames.get(key) || key;
}

/** @hooks 对已完整加载的列表先筛选再分页，切换条件时通知调用方清空勾选
 * @param rows 完整列表
 * @param config 搜索字段、可组合维度和选择清理回调
 * @return 筛选栏、全部匹配项、本页和分页栏。翻页不改变匹配范围
 */
export function useFilteredList<T>(
  rows: T[],
  config: {
    placeholder: string;
    text: (row: T) => unknown[];
    fields?: Record<string, (row: T) => string | string[]>;
    projects?: Library;
    initial?: Record<string, string[]>;
    onFilter?: () => void;
  }
) {
  const [expanded, setExpanded] = useState(false);
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState<Record<string, string[]>>(
    config.initial || {}
  );
  const [size, setSize] = useState(20);
  const [offset, setOffset] = useState(0);
  const fields = Object.entries(config.fields || {});
  const needle = q.toLowerCase().replace(/\s+/g, "");
  const matched = rows.filter(
    (row) =>
      (!needle ||
        config
          .text(row)
          .join(" ")
          .toLowerCase()
          .replace(/\s+/g, "")
          .includes(needle)) &&
      fields.every(([key, get]) => {
        const values = filters[key];
        if (!values?.length) return true;
        const field = get(row);
        return Array.isArray(field)
          ? field.some((v) => values.includes(v))
          : values.includes(field);
      })
  );
  const skip = Math.min(
    offset,
    Math.max(0, Math.ceil(matched.length / size) - 1) * size
  );
  /** @function 重新确定列表范围，清除旧页码和批量选择
   * @param text 搜索词
   * @param next 各维度的筛选值
   */
  function update(text: string, next: Record<string, string[]>) {
    setQ(text);
    setFilters(next);
    setOffset(0);
    config.onFilter?.();
  }
  const active = !!q || Object.values(filters).some((v) => v.length);
  const controls = (
    <div className="list-filters">
      <label className="list-search">
        <Search size={15} />
        <input
          type="search"
          aria-label={config.placeholder}
          placeholder={config.placeholder}
          value={q}
          onChange={(e) => update(e.target.value, filters)}
        />
      </label>
      {fields.length > 0 && (
        <button
          type="button"
          className="act filter-toggle sm:hidden"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "收起" : "筛选"}
          {Object.values(filters).some((v) => v.length) && <span> · 已选</span>}
        </button>
      )}
      {fields.map(([title, get]) => (
        <Options
          key={title}
          title={title}
          projects={title === "项目" ? config.projects : undefined}
          multiple
          options={[...new Set(rows.flatMap(get).filter(Boolean))]}
          value={filters[title] || []}
          change={(next) => update(q, { ...filters, [title]: next })}
        />
      ))}
      <button
        type="button"
        className="act"
        disabled={!active}
        onClick={() => update("", {})}
      >
        <RotateCcw />
        重置
      </button>
    </div>
  );
  const pager =
    matched.length > 10 || (size !== 20 && matched.length > 0) ? (
      <Pagination
        total={matched.length}
        size={size}
        skip={skip}
        change={(start, n) => {
          setOffset(start);
          setSize(n);
        }}
      />
    ) : null;
  return {
    controls,
    filters,
    update,
    matched,
    page: matched.slice(skip, skip + size),
    pager,
    active,
    reset: () => update("", {}),
  };
}

/** @function 在分页列表中分开操作当前页和全部匹配项
 * @param props 当前页、筛选结果、已选 ID 和提交回调
 * @return 针对可见筛选范围的批量选择按钮
 */
export function ListSelection(props: {
  page: { id: string }[];
  matched: { id: string }[];
  selected: string[];
  change: (ids: string[]) => void;
}) {
  const { page, matched, selected, change } = props;
  const current = new Set(page.map((r) => r.id));
  const picked = new Set(selected);
  const allPage = page.every((r) => picked.has(r.id));
  const all = matched.every((r) => picked.has(r.id));
  return (
    <div className="flex flex-wrap gap-2 items-center">
      {page.length < matched.length && (
        <button
          type="button"
          className="act"
          onClick={() =>
            change(
              allPage
                ? selected.filter((id) => !current.has(id))
                : [...new Set([...selected, ...current])]
            )
          }
        >
          {allPage ? "取消本页" : "全选本页"}
        </button>
      )}
      <button
        type="button"
        className="act"
        disabled={!matched.length}
        onClick={() => change(all ? [] : matched.map((r) => r.id))}
      >
        {all && matched.length ? "取消全选" : "全选筛选结果"}
      </button>
    </div>
  );
}
