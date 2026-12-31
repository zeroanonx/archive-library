import { ProjectLabel } from "@/components/ui/project-label";
import { cn } from "@/lib";
import { projectName } from "@/utils";
import { useEffect, useRef, useState, useId } from "react";
import {
  Check,
  ChevronDown,
  Folder,
  Search,
  Clock3,
  ListFilter,
} from "lucide-react";
import { clientNames } from "@/constants";
import type { Library } from "@/type";

/** *********************************** S 选择控件 **************************************** */
/**
 * @function 在当前搜索结果中按客户端筛选，保留无匹配时的已选来源
 * @param props 受控来源、各来源匹配数及总数，收录时省略总数以限定单客户端
 * @return 支持键盘操作的客户端筛选菜单
 */
export function ClientPicker(props: {
  value: string;
  connected: string[];
  counts: Map<string, number>;
  total?: number;
  change: (key: string) => void;
}) {
  const { value, counts, total, change } = props;
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const clients =
    total === undefined
      ? props.connected
      : new Set(["", ...counts.keys(), ...props.connected, value]);
  return (
    <div
      className={cn("relative", total !== undefined && "mt-2")}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          e.preventDefault();
          e.stopPropagation();
          setOpen(false);
          trigger.current?.focus();
        }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          if (!open) {
            setOpen(true);
            return;
          }
          const options = Array.from(
            e.currentTarget.querySelectorAll<HTMLButtonElement>(
              "[aria-pressed]"
            )
          );
          const index = options.indexOf(
            document.activeElement as HTMLButtonElement
          );
          options[
            index < 0
              ? e.key === "ArrowDown"
                ? 0
                : options.length - 1
              : (index + (e.key === "ArrowDown" ? 1 : -1) + options.length) %
                options.length
          ]?.focus();
        }
      }}
    >
      <button
        ref={trigger}
        className="client-filter"
        aria-label={
          "AI 客户端，" + (clientNames.get(value) || value || "全部客户端")
        }
        aria-expanded={open}
        data-filtered={!!value}
        onClick={() => setOpen(!open)}
      >
        <ListFilter size={15} />
        <span className="truncate">
          {clientNames.get(value) || value || "全部客户端"}
        </span>
        {total === undefined && (
          <span className="tabular-nums text-muted">
            {counts.get(value) || 0}
          </span>
        )}
        <ChevronDown className="ml-auto" size={15} />
      </button>
      {open && (
        <div
          role="group"
          aria-label="AI 客户端"
          className="client-menu pick-list"
        >
          {total !== undefined && (
            <p className="text-muted text-xs px-3 py-2">
              当前筛选下已收录的会话。更多历史请到「选择收录」查看。
            </p>
          )}
          {[...clients].map((key) => (
            <button
              key={key}
              aria-pressed={value === key}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                change(key);
                setOpen(false);
                trigger.current?.focus();
              }}
            >
              <span className="truncate">
                {clientNames.get(key) || key || "全部客户端"}
              </span>
              <span className="ml-auto tabular-nums">
                {key ? counts.get(key) || 0 : total}
              </span>
              {key === value && <Check size={14} />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * @function 自绘勾选项，支持空格键切换
 * @param props 可访问名称、勾选状态与变更回调
 * @return 受控复选按钮
 */
export function Tick(props: {
  name: string;
  checked: boolean;
  change: (next: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-label={props.name}
      aria-checked={props.checked}
      className="tick"
      onClick={() => props.change(!props.checked)}
    >
      {props.checked && <Check size={13} strokeWidth={3} />}
    </button>
  );
}

/**
 * @function 以项目名和路径过滤可选项目，保留空路径项目原有的编码
 * @param props 未排除的项目、当前编码值和选择回调
 * @return 支持方向键、回车和 Escape 的内嵌搜索列表
 */
export function ProjectPicker(props: {
  options: Library["projects"];
  names?: Record<string, string>;
  chineseNames?: Record<string, string>;
  value: string[];
  change: (value: string[]) => void;
}) {
  const { options, value, change } = props;
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const [cursor, setCursor] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const list = useId();
  const matches = options.filter((p) =>
    (
      p.path +
      " " +
      projectName(p.path, props.names) +
      " " +
      (props.chineseNames?.[p.path] || "")
    )
      .toLowerCase()
      .includes(term.trim().toLowerCase())
  );
  useEffect(() => {
    if (!open) return;
    search.current?.focus({ preventScroll: true });
    root.current?.scrollIntoView({ block: "nearest" });
  }, [open]);
  useEffect(() => {
    if (open)
      document
        .getElementById(list + cursor)
        ?.scrollIntoView({ block: "nearest" });
  }, [open, list, cursor]);
  /** @function 键盘和鼠标切换单个项目时保留其他选择
   * @param path 项目完整路径
   */
  function toggleProject(path: string) {
    change(
      value.includes(path) ? value.filter((p) => p !== path) : [...value, path]
    );
    dismiss();
  }
  /** @function 选择或撤销后回到触发按钮，保留已确定的值 */
  function dismiss() {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  }
  return (
    <div
      className="picker min-w-0 flex-1"
      ref={root}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(e) => {
        if (!open || e.nativeEvent.isComposing) return;
        if (e.key === "Escape") {
          e.preventDefault();
          dismiss();
        }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          setCursor(
            Math.max(
              0,
              Math.min(
                matches.length - 1,
                cursor + (e.key === "ArrowDown" ? 1 : -1)
              )
            )
          );
        }
        if (
          e.key === "Enter" &&
          matches[cursor] &&
          e.target === search.current
        ) {
          e.preventDefault();
          toggleProject(matches[cursor].path);
        }
      }}
    >
      <button
        type="button"
        ref={trigger}
        className="field flex items-center gap-2 w-full"
        aria-label="排除项目"
        aria-expanded={open}
        aria-haspopup="listbox"
        title={value.join(", ")}
        onClick={() => {
          setTerm("");
          setCursor(
            Math.max(
              0,
              options.findIndex((p) => value.includes(p.path))
            )
          );
          setOpen(!open);
        }}
      >
        <Folder size={16} />
        <span className="truncate">
          {value.length > 1 ? (
            "已选 " + value.length + " 个项目"
          ) : value.length ? (
            <ProjectLabel path={value[0]} library={props} />
          ) : (
            "选择项目"
          )}
        </span>
        <ChevronDown size={16} className="ml-auto" />
      </button>
      {open && (
        <div className="pick-list">
          <label className="flex items-center gap-2 p-3 border-b border-line text-muted">
            <Search size={15} />
            <input
              ref={search}
              className="min-w-0 flex-1 text-ink"
              placeholder="搜索项目名称或路径"
              role="combobox"
              aria-label="搜索项目名称或路径"
              aria-expanded
              aria-controls={list}
              aria-activedescendant={matches.length ? list + cursor : undefined}
              value={term}
              onChange={(e) => {
                setTerm(e.target.value);
                setCursor(0);
              }}
            />
          </label>
          <button
            className="text-accent px-3 py-2"
            disabled={!matches.length}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() =>
              change(
                matches.every((p) => value.includes(p.path))
                  ? []
                  : matches.map((p) => p.path)
              )
            }
          >
            {matches.length && matches.every((p) => value.includes(p.path))
              ? "取消全选"
              : "全选当前结果"}
          </button>
          <div
            aria-multiselectable="true"
            id={list}
            role="listbox"
            aria-label="可排除项目"
            className="max-h-[min(220px,30dvh)] overflow-auto p-1.5"
          >
            {matches.map(({ path, n }, i) => (
              <button
                type="button"
                key={path}
                id={list + i}
                role="option"
                aria-selected={value.includes(path)}
                tabIndex={-1}
                data-active={cursor === i}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => toggleProject(path)}
                title={path}
              >
                <Folder size={16} />
                <span className="min-w-0 flex-1">
                  <ProjectLabel path={path} library={props} />
                  <small className="block truncate text-muted">
                    {path || "无路径"}
                  </small>
                </span>
                {value.includes(path) ? (
                  <Check size={16} />
                ) : (
                  <small>{n}</small>
                )}
              </button>
            ))}
            {!matches.length && (
              <p className="p-4 text-center text-muted">没有可选项目</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * @function 按本地 24 小时制选择小时与分钟，保持接口的 HH:mm 格式
 * @param props 当前时间、计划启用状态及更新时间回调
 * @return 可键盘操作的双列时间选择器
 */
export function TimePicker(props: {
  time: string;
  disabled: boolean;
  change: (time: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const values = props.time.split(":");
  useEffect(() => {
    if (open)
      root.current
        ?.querySelectorAll<HTMLElement>("[aria-checked=true]")
        .forEach((el, i) => {
          el.scrollIntoView({ block: "nearest" });
          if (!i) el.focus({ preventScroll: true });
        });
  }, [open]);
  return (
    <div
      ref={root}
      className="time-control"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(e) => {
        if (open && e.key === "Escape") {
          e.preventDefault();
          setOpen(false);
          trigger.current?.focus();
        }
      }}
    >
      <button
        type="button"
        ref={trigger}
        aria-label="每日同步时间"
        aria-expanded={open}
        disabled={props.disabled}
        className="field w-full flex justify-between gap-1 items-center tabular-nums"
        onClick={() => setOpen(!open)}
      >
        <Clock3 size={16} />
        {props.time}
        <ChevronDown size={14} />
      </button>
      {open && !props.disabled && (
        <div className="pick-list grid grid-cols-2 p-1.5 gap-1">
          {[24, 60].map((limit, i) => (
            <div
              key={limit}
              role="radiogroup"
              aria-label={i ? "分钟" : "小时"}
              className="max-h-40 overflow-auto"
            >
              {Array.from({ length: limit }, (_, n) => {
                const label = String(n).padStart(2, "0");
                return (
                  <button
                    key={label}
                    type="button"
                    role="radio"
                    aria-checked={label === values[i]}
                    tabIndex={label === values[i] ? 0 : -1}
                    onKeyDown={(e) => {
                      if (!["ArrowDown", "ArrowUp"].includes(e.key)) return;
                      e.preventDefault();
                      const target = e.currentTarget.parentElement?.children[
                        (n + (e.key === "ArrowDown" ? 1 : -1) + limit) % limit
                      ] as HTMLButtonElement;
                      target.focus();
                      target.click();
                    }}
                    onClick={() => {
                      const next = values.slice();
                      next[i] = label;
                      props.change(next.join(":"));
                    }}
                  >
                    {label}
                    {i ? "分" : "时"}
                  </button>
                );
              })}
            </div>
          ))}
          <button
            type="button"
            className="act col-span-2"
            onClick={() => {
              setOpen(false);
              trigger.current?.focus();
            }}
          >
            完成
          </button>
        </div>
      )}
    </div>
  );
}
/** *********************************** E 选择控件 **************************************** */

/**
 * @function 原生 dialog 的遮罩点击会落在 dialog 元素上，按边界区分内部留白
 * @param event 当前弹窗点击事件
 * @return 是否点击了外部遮罩
 */
export function isBackdrop(event: React.MouseEvent<HTMLDialogElement>) {
  if (event.target !== event.currentTarget) return false;
  const box = event.currentTarget.getBoundingClientRect();
  return (
    event.clientX < box.left ||
    event.clientX >= box.right ||
    event.clientY < box.top ||
    event.clientY >= box.bottom
  );
}
