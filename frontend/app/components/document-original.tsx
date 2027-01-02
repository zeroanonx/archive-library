"use client";
import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { readOriginal } from "@/api";

/** @function 阅读区直接加载原件，列表点击后加载，关闭或切换资料时取消请求并释放本地地址
 * @param props 已入库资料 ID、可选的文件名入口和阅读区内嵌模式
 * @return 原件预览和下载入口，仅对图片及纯文本内嵌显示
 */
export function DocumentOriginal(props: {
  id: string;
  children?: React.ReactNode;
  inline?: boolean;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(!!props.inline);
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
  const preview = error ? (
    <span role="alert">{error}</span>
  ) : file ? (
    file.image ? (
      // 原图来自已鉴权的本地 Blob，不经过图片优化服务。
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={file.url}
        alt={file.name}
        className={
          props.inline
            ? "mx-auto max-w-full max-h-full object-contain"
            : "max-h-[60dvh] mx-auto object-contain"
        }
      />
    ) : (
      <span className="block whitespace-pre-wrap wrap-anywhere leading-7">
        {file.text ?? "请下载原件，使用本机应用查看完整格式。"}
      </span>
    )
  ) : (
    "正在校验原件…"
  );
  if (props.inline)
    return (
      <div className="h-full text-sm">
        {file?.image ? (
          <>
            <button
              type="button"
              aria-label={"放大图片 " + file.name}
              className="flex w-full h-full items-start justify-center cursor-zoom-in"
              onClick={() => modal.current?.showModal()}
            >
              {preview}
            </button>
            <dialog
              ref={modal}
              className="lightbox"
              aria-label={file.name}
              onClick={() => modal.current?.close()}
            >
              <button aria-label="关闭图片">
                <X />
              </button>
              {preview}
            </dialog>
          </>
        ) : (
          preview
        )}
      </div>
    );
  return (
    <>
      <button
        type="button"
        className={props.children ? "file-name" : "hub-action"}
        onClick={() => {
          modal.current?.showModal();
          setOpen(true);
        }}
      >
        {props.children ?? "查看原件"}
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
        {preview}
        {file && (
          <a className="act" download={file.name} href={file.url}>
            下载原件
          </a>
        )}
      </dialog>
    </>
  );
}
