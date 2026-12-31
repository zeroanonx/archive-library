import { isBackdrop } from "@/components/ui/controls";
import { useRef, useState } from "react";
import { SlidersHorizontal, Star, X } from "lucide-react";

/** *********************************** S 联合筛选 **************************************** */
export type Filters = {
  start: string;
  end: string;
  branch: string;
  starred: boolean;
};
/** @constant 空日期范围与空分支表示全部 */
export const initialFilters: Filters = {
  start: "",
  end: "",
  branch: "",
  starred: false,
};

/**
 * @function 用本机日期与索引中归档日期比较，范围包含首尾两天
 * @param props 当前筛选值、项目下的分支和提交入口
 * @return 收藏开关、可检索分支与日期范围
 */
export function FiltersBar(props: {
  value: Filters;
  branches: string[];
  change: (v: Filters) => void;
}) {
  const { value, branches, change } = props;
  const dialog = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState(value);
  const [term, setTerm] = useState("");
  const invalid =
    [draft.start, draft.end].some(
      (v) =>
        v &&
        (!/^\d{4}-\d\d-\d\d$/.test(v) ||
          !Number.isFinite(Date.parse(v)) ||
          new Date(v).toISOString().slice(0, 10) !== v)
    ) || !!(draft.start && draft.end && draft.start > draft.end);
  const active = [value.start, value.end, value.branch].filter(Boolean).length;
  return (
    <div className="flex items-center gap-1">
      <button
        className="icon"
        aria-label="仅看收藏"
        title="仅看收藏"
        aria-pressed={value.starred}
        onClick={() => change({ ...value, starred: !value.starred })}
      >
        <Star size={16} fill={value.starred ? "currentColor" : "none"} />
      </button>
      <button
        className="icon relative"
        aria-label="日期与分支筛选"
        title="日期与分支筛选"
        aria-pressed={!!active}
        onClick={() => {
          setDraft(value);
          setTerm("");
          dialog.current?.showModal();
        }}
      >
        <SlidersHorizontal size={16} />
        {!!active && (
          <span className="absolute -top-1 -right-1 text-[10px] rounded-full bg-accent text-on-accent w-4">
            {active}
          </span>
        )}
      </button>
      <dialog
        className="manager"
        ref={dialog}
        onClick={(e) => {
          if (isBackdrop(e)) dialog.current?.close();
        }}
        aria-label="日期与分支筛选"
      >
        <div className="manager-title">
          <h2 className="font-semibold">日期与分支筛选</h2>
          <button
            className="icon ml-auto"
            aria-label="关闭筛选"
            onClick={() => dialog.current?.close()}
          >
            <X size={18} />
          </button>
        </div>
        <div className="manager-body overflow-auto space-y-4">
          <h3>归档日期</h3>
          <div className="flex gap-2 flex-wrap">
            {[1, 7, 30, 90].map((days) => (
              <button
                key={days}
                className="act"
                onClick={() => {
                  const day = new Date();
                  const local = new Intl.DateTimeFormat("sv-SE");
                  const end = local.format(day);
                  day.setDate(day.getDate() - days + 1);
                  setDraft({ ...draft, start: local.format(day), end });
                }}
              >
                {days === 1 ? "今天" : "近 " + days + " 天"}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3">
            {(["start", "end"] as const).map((key) => (
              <label key={key}>
                {key === "start" ? "开始日期" : "结束日期"}
                <input
                  placeholder="YYYY-MM-DD"
                  className="field block w-full mt-1"
                  maxLength={10}
                  value={draft[key]}
                  onChange={(e) =>
                    setDraft({ ...draft, [key]: e.target.value })
                  }
                />
              </label>
            ))}
          </div>
          {invalid && (
            <p className="text-critical">
              请填写有效日期，结束日期不能早于开始日期。
            </p>
          )}
          <h3 className="break-all">分支 · {draft.branch || "全部"}</h3>
          <input
            type="search"
            className="field w-full"
            placeholder="搜索分支"
            aria-label="搜索分支"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
          />
          <div className="max-h-[24dvh] overflow-auto">
            {[
              "",
              ...branches.filter((b) =>
                b.toLowerCase().includes(term.trim().toLowerCase())
              ),
            ].map((branch) => (
              <button
                className={
                  "block w-full rounded-lg text-left break-all p-2 " +
                  (branch === draft.branch
                    ? "bg-wash text-accent"
                    : "hover:bg-soft")
                }
                key={branch}
                aria-pressed={branch === draft.branch}
                onClick={() => setDraft({ ...draft, branch })}
              >
                {branch || "全部分支"}
              </button>
            ))}
          </div>
          <div className="flex justify-end gap-2">
            <button
              className="act"
              onClick={() => {
                change({ ...initialFilters, starred: value.starred });
                dialog.current?.close();
              }}
            >
              重置日期与分支
            </button>
            <button
              className="act primary"
              disabled={invalid}
              onClick={() => {
                change(draft);
                dialog.current?.close();
              }}
            >
              应用筛选
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
/** *********************************** E 联合筛选 **************************************** */

/** *********************************** S 分栏尺寸 **************************************** */
/**
 * @function 通过指针捕获或方向键改变左侧相邻栏宽度，双击恢复默认
 * @param props 两栏名称与各自可用宽度
 * @return 桌面分隔条
 */
export function Divider(props: { name: string; min: number; max: number }) {
  const start = useRef({ x: 0, width: 0 });
  const [width, setWidth] = useState<number>();
  /** @function 将栏宽限制在桌面可用范围，保留阅读区
   * @param el 当前分隔条
   * @param next 目标像素值，省略时恢复默认
   */
  function resize(el: HTMLElement, next?: number) {
    const pane = el.previousElementSibling as HTMLElement;
    const size =
      next === undefined
        ? undefined
        : Math.round(Math.min(props.max, Math.max(props.min, next)));
    pane.style.setProperty("--pane-size", size ? size + "px" : "");
    setWidth(size);
  }
  return (
    <div
      role="separator"
      aria-label={props.name}
      aria-orientation="vertical"
      aria-valuemin={props.min}
      aria-valuemax={props.max}
      aria-valuenow={width ?? props.min}
      tabIndex={0}
      className="divider"
      onDoubleClick={(e) => resize(e.currentTarget)}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        start.current = {
          x: e.clientX,
          width: e.currentTarget.previousElementSibling!.clientWidth,
        };
      }}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          resize(
            e.currentTarget,
            start.current.width + e.clientX - start.current.x
          );
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault();
          resize(
            e.currentTarget,
            e.currentTarget.previousElementSibling!.clientWidth +
              (e.key === "ArrowRight" ? 12 : -12)
          );
        }
      }}
    />
  );
}
/** *********************************** E 分栏尺寸 **************************************** */
