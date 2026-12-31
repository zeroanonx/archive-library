/** @function 展示任务进度。未收到有效计数时省略 value，避免把等待时间当作完成比例
 * @param props 任务名称、真实处理数量、更新时间和显示模式
 * @return 带可访问名称的进度条，可在已有标题的区域单独显示
 */
export function TaskProgress(props: {
  label: string;
  done?: number;
  total?: number;
  at?: string;
  compact?: boolean;
  finished?: boolean;
  awaitingCounts?: boolean;
}) {
  const { label, done, total, at, compact, finished } = props;
  const counted =
    done !== undefined &&
    total !== undefined &&
    total > 0 &&
    done >= 0 &&
    done <= total;
  const value = counted ? done / total : finished ? 1 : undefined;
  return (
    <span className="block w-full min-w-0 text-xs text-muted">
      {!compact && (
        <span
          className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 tabular-nums"
          aria-live="polite"
        >
          <span className="mr-auto font-medium text-ink">{label}</span>
          {at && <time>{at}</time>}
          {value === undefined && props.awaitingCounts && (
            <span>等待进度回传</span>
          )}
          {value !== undefined && (
            <span className="font-medium text-accent">
              {counted &&
                done.toLocaleString() + " / " + total.toLocaleString() + " · "}
              {Math.floor(value * 100)}%
            </span>
          )}
        </span>
      )}
      <progress
        className="task-meter"
        aria-label={label}
        value={value}
        max={1}
      />
    </span>
  );
}
