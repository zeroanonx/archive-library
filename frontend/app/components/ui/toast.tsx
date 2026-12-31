"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { CircleAlert, CircleCheck, X } from "lucide-react";

import { Toast } from "radix-ui";

type Notify = (message: string, tone?: "success" | "error") => void;
const ToastContext = createContext<Notify | null>(null);

/** @hooks 获取全站短提示入口，不在页面内重复展示同一回执
 * @return 发送提示的函数
 */
export function useToast() {
  const notify = useContext(ToastContext);
  if (!notify) throw new Error("缺少 ToastProvider");
  return notify;
}

/** @function 同时只保留最近一次操作提示，替换或卸载时取消旧计时器
 * @param children 共用反馈区域的页面
 * @return 页面和不占用布局、不抢焦点的提示
 */
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const sequence = useRef(0);
  const [notice, setNotice] = useState<{
    id: number;
    message: string;
    error: boolean;
    target: Element;
  }>();
  const notify = useCallback<Notify>((message, tone) => {
    // 原生模态框会使外部节点不可访问，提示与读屏公告都进入同一层。
    setNotice({
      id: ++sequence.current,
      message,
      error: tone === "error",
      target: document.querySelector("dialog[open]") || document.body,
    });
  }, []);
  useEffect(() => {
    if (!notice) return;
    const clear = () => setNotice(undefined);
    notice.target.addEventListener("close", clear);
    return () => notice.target.removeEventListener("close", clear);
  }, [notice]);
  return (
    <ToastContext.Provider value={notify}>
      {children}
      {notice &&
        createPortal(
          <Toast.Provider
            label="操作提示"
            announcerContainer={notice.target}
            duration={notice.error ? 4500 : 2500}
          >
            <Toast.Root
              className="desk-toast"
              data-error={notice.error || undefined}
              onOpenChange={(open) => {
                if (!open)
                  setNotice((current) =>
                    current === notice ? undefined : current
                  );
              }}
            >
              {notice.error ? (
                <CircleAlert aria-hidden size={16} />
              ) : (
                <CircleCheck aria-hidden size={16} />
              )}
              <Toast.Description>{notice.message}</Toast.Description>
              <Toast.Close aria-label="关闭提示" className="icon">
                <X size={14} />
              </Toast.Close>
            </Toast.Root>
            <Toast.Viewport
              label="操作提示 ({hotkey})"
              className="desk-notices"
            />
          </Toast.Provider>,
          notice.target,
          String(notice.id)
        )}
    </ToastContext.Provider>
  );
}
