"use client";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Options } from "./options";

/** @function 将列表偏移量换算为页码，保留首尾页并压缩远处的页码
 * @param props 总条数、偏移量、每页条数和页面切换回调
 * @return 支持更改容量和键盘跳转的分页栏
 */
export function Pagination({
  total,
  skip,
  size,
  change,
}: {
  total: number;
  skip: number;
  size: number;
  change: (skip: number, size: number) => void;
}) {
  if (!total) return null;
  const page = Math.floor(skip / size) + 1;
  const end = Math.ceil(total / size);
  const center = Math.max(3, Math.min(page, end - 2));
  const pages = Array.from(
    new Set([1, center - 1, center, center + 1, end])
  ).filter((n) => n <= end);
  return (
    <nav aria-label="列表分页" className="list-pages">
      <span className="mr-auto text-muted">共 {total.toLocaleString()} 条</span>
      <Options
        title="每页条数"
        compact
        options={["10 条/页", "20 条/页", "50 条/页"]}
        value={[size + " 条/页"]}
        change={(v) => change(0, parseInt(v[0], 10))}
      />
      <div className="flex items-center gap-1">
        <button
          aria-label="上一页"
          disabled={page <= 1}
          onClick={() => change(skip - size, size)}
        >
          <ChevronLeft size={15} />
        </button>
        {pages.map((n, i) => (
          <span className="flex items-center gap-1" key={n}>
            {n - pages[i - 1] > 1 && <span className="text-muted">…</span>}
            <button
              aria-current={page === n ? "page" : undefined}
              onClick={() => change((n - 1) * size, size)}
            >
              {n}
            </button>
          </span>
        ))}
        <button
          aria-label="下一页"
          disabled={page >= end}
          onClick={() => change(skip + size, size)}
        >
          <ChevronRight size={15} />
        </button>
      </div>
      <form
        key={page}
        className="flex items-center gap-2 text-muted"
        onSubmit={(e) => {
          e.preventDefault();
          const n = Number(new FormData(e.currentTarget).get("page"));
          if (Number.isInteger(n) && n >= 1 && n <= end)
            change((n - 1) * size, size);
        }}
      >
        前往
        <input
          name="page"
          aria-label="跳转页码"
          className="w-12 rounded-lg h-8 text-center border border-line text-ink"
          inputMode="numeric"
          defaultValue={page}
        />
        <button type="submit" aria-label="跳转">
          页
        </button>
      </form>
    </nav>
  );
}
