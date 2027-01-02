"use client";
import { Copy, Send } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { manage } from "@/api";
import { useToast } from "@/components/ui/toast";
import type { Operation } from "@/type";

/** *********************************** S 任务交接 **************************************** */
/** @function 仅在服务端确认排队后从按钮飞入当前可见的任务中心入口，减弱动态效果时直接更新
 * @param button 发起提交的按钮，弹窗内优先定位弹窗标题栏
 * @return 动画结束后释放临时图标，再刷新队列数字
 */
async function flyToCenter(button: HTMLButtonElement) {
  const dialog = button.closest("dialog");
  const target =
    dialog?.querySelector<HTMLElement>("[data-task-center]") ??
    document.querySelector<HTMLElement>("[data-task-center]");
  if (
    !target ||
    !button.isConnected ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  )
    return;
  const from = button.getBoundingClientRect(),
    to = target.getBoundingClientRect();
  const x = from.left + from.width / 2 - 16,
    y = from.top + from.height / 2 - 16;
  const endX = to.left + to.width / 2 - 16,
    endY = to.top + to.height / 2 - 16;
  const token = document.createElement("span");
  token.setAttribute("aria-hidden", "true");
  token.className =
    "fixed top-0 left-0 z-[9999] size-8 grid place-items-center rounded-full bg-accent text-surface shadow-lg pointer-events-none";
  const icon = button.querySelector("svg");
  if (icon) token.append(icon.cloneNode(true));
  (dialog ?? document.body).append(token);
  try {
    await token.animate(
      [
        { transform: `translate(${x}px,${y}px) scale(.65)`, opacity: 0 },
        {
          transform: `translate(${x + (endX - x) * 0.23}px,${Math.max(5, y + (endY - y) * 0.54 - 45)}px) scale(1.14)`,
          opacity: 1,
          offset: 0.43,
        },
        {
          transform: `translate(${endX}px,${endY}px) scale(.08)`,
          opacity: 0.2,
        },
      ],
      { duration: 540, easing: "cubic-bezier(.25,.65,.55,1)", fill: "forwards" }
    ).finished;
    target.animate(
      [
        { transform: "scale(1)" },
        { transform: "scale(1.07)" },
        { transform: "scale(1)" },
      ],
      { duration: 220 }
    );
  } finally {
    token.remove();
  }
}

/** @function 各业务页共用的提交与复制入口，已有票据仅切换交接方式，不重置分析进度
 * @param props 任务类型、锁定范围、禁用条件和成功回调
 * @return 两个任务操作和失败提示
 */
export function TaskActions(props: {
  operation: Operation;
  disabled?: boolean;
  onSuccess?: () => void;
}) {
  const client = useQueryClient();
  const notify = useToast();
  const existing = props.operation.action === "deliver_task";
  const job = useMutation({
    retry: false,
    mutationFn: ({
      delivery,
    }: {
      delivery: "queue" | "copy";
      button: HTMLButtonElement;
    }) => manage({ ...props.operation, delivery }),
    onSuccess: async (result, { delivery, button }) => {
      if (!result.taskIds?.length) {
        notify(result.message);
        return;
      }
      if (delivery === "copy" && result.prompt) {
        try {
          await navigator.clipboard.writeText(result.prompt);
          notify("已复制指令");
        } catch {
          window.prompt("无法写入剪贴板，请手动复制指令", result.prompt);
        }
      } else {
        await flyToCenter(button);
        notify("已提交任务中心");
      }
      props.onSuccess?.();
      await client.invalidateQueries();
    },
  });
  return (
    <span className="task-actions">
      <button
        type="button"
        className="hub-action"
        title={existing ? "转交任务中心，保留已有进度" : "提交任务中心"}
        aria-label={existing ? "转交任务中心" : "提交任务中心"}
        disabled={job.isPending || props.disabled}
        onClick={(e) =>
          job.mutate({ delivery: "queue", button: e.currentTarget })
        }
      >
        <Send size={14} />
        {existing ? "转交任务中心" : "提交任务"}
      </button>
      <button
        type="button"
        className="hub-action"
        title="复制指令"
        aria-label="复制指令"
        disabled={job.isPending || props.disabled}
        onClick={(e) =>
          job.mutate({ delivery: "copy", button: e.currentTarget })
        }
      >
        <Copy size={14} />
        <span className="sr-only">复制指令</span>
      </button>
      {job.error && <span role="alert">{job.error.message}</span>}
    </span>
  );
}
/** *********************************** E 任务交接 **************************************** */
