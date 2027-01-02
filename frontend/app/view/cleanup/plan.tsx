import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { read } from "@/api";
import { useAction } from "@/hooks";
import type { Session, Review } from "@/type";

/** @function 按需读取方案涉及的消息并切换清理前后预览，用户只能决定整个方案，不能替换段落范围
 * @param props 会话、方案指纹及已有决定
 * @return 原文对照与确认、保留或撤销入口
 */
export function Plan(props: {
  row: Session & { review?: Review };
  plan: string;
  decided?: "accept" | "reject";
}) {
  const { row, plan, decided } = props;
  const [open, setOpen] = useState(false);
  const job = useAction();
  const [clean, setClean] = useState(false);
  const preview = useQuery({
    queryKey: ["paragraph-preview", row.id, row.signature, plan],
    queryFn: ({ signal }) => read("messages", { id: row.id, plan }, signal),
    enabled: open && !decided,
  });
  const action = {
    action: "paragraphs",
    id: row.id,
    signature: row.signature,
    plan,
  };
  return (
    <div className="space-y-2">
      {decided ? (
        <div className="hub-row">
          {decided === "accept" ? "已清理阅读版" : "已保留原文"}
          <button
            className="act"
            disabled={job.isPending}
            onClick={() => job.mutate({ ...action, mode: "undo" })}
          >
            撤销决定
          </button>
        </div>
      ) : (
        <details onToggle={(e) => setOpen(e.currentTarget.open)}>
          <summary>
            核对 AI 方案 · 拟移除 {row.review?.paragraphs?.length} 段
          </summary>
          {preview.isLoading && <p>正在核对原文</p>}
          {preview.error && <p role="alert">方案无法读取，请刷新重试。</p>}
          {!!preview.data?.length && (
            <button
              className="act"
              aria-pressed={clean}
              onClick={() => setClean(!clean)}
            >
              {clean ? "查看原文对照" : "预览清理后内容"}
            </button>
          )}
          {preview.data?.map((m) => (
            <section key={m.line} className="my-3">
              <b>
                原文第 {m.line} 行 ·{" "}
                {row.id.startsWith("documents:")
                  ? "文档正文"
                  : m.role === "user"
                    ? "提问"
                    : "回答"}
              </b>
              {m.parts?.map((text, i) => {
                const hint = row.review?.paragraphs?.find(
                  (h) => h.line === m.line && h.part === i + 1
                );
                if (clean && hint) return null;
                return (
                  <div key={i} className="my-2">
                    <p className="text-xs">
                      {hint ? "拟移除 · " + hint.reason : "保留"}
                    </p>
                    <div className="whitespace-pre-wrap wrap-anywhere">
                      {hint ? <del>{text}</del> : text}
                    </div>
                  </div>
                );
              })}
            </section>
          ))}
          {preview.data?.length && !preview.error ? (
            <div className="hub-row">
              <button
                className="act primary"
                disabled={job.isPending}
                onClick={() => job.mutate({ ...action, mode: "accept" })}
              >
                接受方案，仅清理阅读版
              </button>
              <button
                className="act"
                disabled={job.isPending}
                onClick={() => job.mutate({ ...action, mode: "reject" })}
              >
                拒绝方案，保留原文
              </button>
            </div>
          ) : null}
        </details>
      )}
      {job.error && <p role="alert">{job.error.message}</p>}
    </div>
  );
}
