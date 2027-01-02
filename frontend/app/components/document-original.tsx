"use client";
import { useEffect, useRef, useState } from "react";
import { readOriginal } from "@/api";

/** @function 用户展开证据后才读取原件，关闭或切换资料时取消请求并释放本地地址
 * @param props 已入库资料 ID
 * @return 原件预览和下载入口，仅对图片及纯文本内嵌显示
 */
export function DocumentOriginal(props: { id: string }) {
  const modal = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<{
    name: string;
    url: string;
    text?: string;
    image: boolean;
  }>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let url = "";
    void readOriginal(props.id, controller.signal)
      .then(async ({ blob, name }) => {
        const image = /\.(png|bmp|webp|jpe?g)$/i.test(name);
        const text = /\.(md|markdown|txt|csv|jsonl?|log|rst|tsv|ya?ml)$/i.test(
          name
        )
          ? await blob.text()
          : undefined;
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setFile({ name, url, text, image });
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [open, props.id]);
  return (
    <>
      <button
        type="button"
        className="hub-action"
        onClick={() => {
          modal.current?.showModal();
          setOpen(true);
        }}
      >
        查看原件
      </button>
      <dialog
        ref={modal}
        aria-label="查看原件"
        className="m-auto max-h-[86dvh] w-[min(46rem,92vw)] rounded-xl p-5 space-y-3 wrap-anywhere backdrop:bg-black/40"
        onClose={() => {
          setOpen(false);
          setFile(undefined);
          setError("");
        }}
      >
        <span className="flex items-center gap-3">
          <b>{file?.name || "原件"}</b>
          <button
            className="act ml-auto"
            onClick={() => modal.current?.close()}
          >
            关闭
          </button>
        </span>
        {error ? (
          <span role="alert">{error}</span>
        ) : file ? (
          <>
            {file.image ? (
              // 原图来自已鉴权的本地 Blob，不经过图片优化服务。
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={file.url}
                alt={file.name}
                className="max-h-[60dvh] mx-auto object-contain"
              />
            ) : (
              <span className="block whitespace-pre-wrap">
                {file.text ?? "请下载原件，使用本机应用查看完整格式。"}
              </span>
            )}
            <a className="act" download={file.name} href={file.url}>
              下载原件
            </a>
          </>
        ) : (
          "正在校验原件…"
        )}
      </dialog>
    </>
  );
}
