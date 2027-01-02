"use client";
import { ProjectLabel } from "@/components/ui/project-label";
import type { Library } from "@/type";
import { useState } from "react";
import { Popover, Select } from "radix-ui";
import { Check, ChevronDown } from "lucide-react";

/** @function 选择筛选值。单选后关闭，多选保留弹层供连续选择
 * @param props 选项、选中值及父页面的更新回调
 * @return 可搜索的下拉框，紧凑模式用于分页
 */
export function Options(props: {
  title: string;
  options: string[];
  value: string[];
  multiple?: boolean;
  compact?: boolean;
  container?: React.RefObject<HTMLDialogElement | null>;
  projects?: Pick<Library, "names" | "chineseNames">;
  counts?: Record<string, number>;
  change: (next: string[]) => void;
}) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [portal, setPortal] = useState<HTMLElement | null>(null);
  const items = props.options.filter((v) =>
    [v, props.projects?.names?.[v], props.projects?.chineseNames?.[v]]
      .join(" ")
      .toLowerCase()
      .includes(text.trim().toLowerCase())
  );
  const value = props.value.join("、") || "全部";
  return (
    <Popover.Root
      open={open}
      onOpenChange={(next) => {
        if (next) setPortal(props.container?.current || null);
        setOpen(next);
        setText("");
      }}
    >
      <Popover.Trigger
        type="button"
        className="filter-select"
        aria-label={props.title + " " + value}
        title={value}
      >
        {!props.compact && (
          <span className="text-muted shrink-0">{props.title}</span>
        )}
        {props.projects && props.value.length === 1 ? (
          <ProjectLabel path={value} library={props.projects} />
        ) : (
          <span className="truncate">{value}</span>
        )}
        <ChevronDown size={14} className="ml-auto shrink-0 text-muted" />
      </Popover.Trigger>
      <Popover.Portal container={portal}>
        <Popover.Content
          align="start"
          sideOffset={5}
          collisionPadding={12}
          aria-label={props.title}
          className="filter-options"
          onCloseAutoFocus={() => setText("")}
        >
          {props.options.length > 10 || props.projects ? (
            <input
              className="field w-full mb-1"
              type="search"
              aria-label={"查找" + props.title}
              placeholder={"查找" + props.title}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          ) : null}
          <div className="min-h-0 overflow-y-auto">
            {!props.compact && (
              <button
                type="button"
                aria-pressed={!props.value.length}
                onClick={() => {
                  props.change([]);
                  setOpen(false);
                }}
              >
                全部{!props.value.length && <Check size={15} />}
              </button>
            )}
            {items.map((v) => {
              const selected = props.value.includes(v);
              return (
                <button
                  type="button"
                  key={v}
                  aria-pressed={selected}
                  onClick={() => {
                    props.change(
                      props.multiple
                        ? selected
                          ? props.value.filter((x) => x !== v)
                          : [...props.value, v]
                        : [v]
                    );
                    if (!props.multiple) setOpen(false);
                  }}
                >
                  {props.projects ? (
                    <ProjectLabel path={v} library={props.projects} />
                  ) : (
                    <span className="wrap-anywhere">{v}</span>
                  )}
                  {props.counts && (
                    <span className="ml-auto text-muted">
                      {props.counts[v]}
                    </span>
                  )}
                  {selected && <Check size={15} className="shrink-0" />}
                </button>
              );
            })}
            {!items.length && (
              <p className="p-3 text-muted text-xs">暂无匹配项</p>
            )}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** @function 固定范围单选保留表单必填校验，显示名称与提交值分别传入
 * @param props 字段名称、可选项、当前值及变更回调
 * @return 支持方向键及键入定位的单选菜单
 */
export function SingleChoice(props: {
  title: string;
  value: string;
  options: { value: string; label: string }[];
  disabled?: boolean;
  required?: boolean;
  change: (value: string) => void;
}) {
  return (
    <Select.Root
      value={props.value}
      onValueChange={props.change}
      disabled={props.disabled}
      required={props.required}
    >
      <Select.Trigger
        className="filter-select single-choice"
        aria-label={props.title}
      >
        <Select.Value placeholder={props.title} />
        <ChevronDown size={14} className="ml-auto text-muted" />
      </Select.Trigger>
      <Select.Portal>
        <Select.Content
          position="popper"
          sideOffset={5}
          collisionPadding={12}
          className="filter-options choice-options"
        >
          <Select.Viewport>
            {props.options.map(({ value, label }) => (
              <Select.Item key={value} value={value} className="choice-item">
                <Select.ItemText>{label}</Select.ItemText>
                <Select.ItemIndicator>
                  <Check size={15} />
                </Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Viewport>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  );
}
