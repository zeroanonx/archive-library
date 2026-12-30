import { Highlight, matches } from "./highlight";
import { useState, useRef, useEffect, memo } from "react";
import Markdown, { defaultUrlTransform } from "react-markdown";
import gfm from "remark-gfm";
import { ImageOff, Expand, X, ExternalLink } from "lucide-react";
import type { Message } from "./archive";

/** *********************************** S 图片预览 **************************************** */
/**
 * @function 图片进入阅读区后才请求原始归档，切换消息时取消请求并释放对象地址
 * @param props 会话 ID、原始行号、附件序号或 Markdown 引用及替代文字
 * @return 缩略图、全图或不可用提示，外链仅由用户主动打开
 */
function Picture(props: {
  id: string;
  line: number;
  slot?: number;
  src?: string;
  alt: string;
}) {
  const { id, line, slot, src, alt } = props;
  const [image, setImage] = useState<string>();
  const [failed, setFailed] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);
  const modal = useRef<HTMLDialogElement>(null);
  const external = src && /^https?:\/\//i.test(src);
  const inline = src && /^data:image\/(png|jpeg|webp|gif);base64,/i.test(src);
  useEffect(() => {
    if (external || inline || !anchor.current) return;
    let address = "";
    const controller = new AbortController();
    const observer = new IntersectionObserver(
      async (entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        observer.disconnect();
        const params = new URLSearchParams({ id, line: String(line) });
        if (slot !== undefined) params.set("slot", String(slot));
        else params.set("src", src || "");
        try {
          const response = await fetch("/picture?" + params, {
            signal: controller.signal,
            headers: {
              Authorization: "Bearer " + sessionStorage.getItem("access"),
            },
          });
          if (response.status !== 200) throw Error();
          const blob = await response.blob();
          if (!controller.signal.aborted) {
            address = URL.createObjectURL(blob);
            setImage(address);
          }
        } catch {
          if (!controller.signal.aborted) setFailed(true);
        }
      },
      { rootMargin: "240px" }
    );
    observer.observe(anchor.current);
    return () => {
      observer.disconnect();
      controller.abort();
      if (address) URL.revokeObjectURL(address);
    };
  }, [id, line, slot, src, external, inline]);
  if (external)
    return (
      <a href={src} target="_blank" rel="noreferrer">
        <ExternalLink className="inline" size={14} /> {alt} · 打开外部图片
      </a>
    );
  const url = inline ? src : image;
  return (
    <span ref={anchor} className="picture">
      {failed ? (
        <span
          title={src}
          className="inline-flex items-center gap-2 text-muted text-sm"
        >
          <ImageOff size={16} />
          {alt} · 图片不可用
        </span>
      ) : url ? (
        <button
          type="button"
          aria-label={"放大图片 " + alt}
          onClick={() => modal.current?.showModal()}
        >
          {/* 原始归档使用临时 Blob 地址，不经过 Next 图片优化服务。 */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={url} alt={alt} onError={() => setFailed(true)} />
          <Expand size={16} />
        </button>
      ) : (
        <span className="text-muted text-xs">读取图片…</span>
      )}
      <dialog
        ref={modal}
        className="lightbox"
        onClick={() => modal.current?.close()}
      >
        <button aria-label="关闭图片">
          <X />
        </button>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {url && !failed && <img src={url} alt={alt} />}
      </dialog>
    </span>
  );
}
/** *********************************** E 图片预览 **************************************** */

/** *********************************** S 富文本阅读 **************************************** */
type MarkdownNode = {
  type: string;
  value?: string;
  children?: MarkdownNode[];
  url?: string;
  alt?: string;
};
/**
 * @function 仅将独立的 HTML 图片节点转为 Markdown 图片，避免误改代码块或执行标签属性
 * @return Markdown 语法树处理器
 */
function imageTags() {
  return function visit(node: MarkdownNode) {
    if (
      node.type === "html" &&
      node.value &&
      /^<img\s[^>]*>$/i.test(node.value)
    ) {
      const src = node.value.match(/\ssrc=["']([^"']+)["']/i)?.[1];
      if (src) {
        node.type = "image";
        node.url = src;
        node.alt = node.value.match(/\salt=["']([^"']+)["']/i)?.[1] || "图片";
        delete node.value;
      }
    }
    node.children?.forEach(visit);
  };
}

/**
 * @function 补丁保留原始行和增删标记，对话使用 GFM 安全渲染，禁止执行历史 HTML
 * @param props 会话及附有原文件行号的消息
 * @return 包含本行图片的消息正文
 */
export const Body = memo(function Body(props: {
  id: string;
  message: Message;
  keyword: string;
}) {
  const { id, message } = props;
  const { body, line, role } = message;
  if (role === "patch_attempt")
    return (
      <div className="body">
        <pre>
          {body.split(/(?<=\n)/).map((line, i) => (
            <span
              key={i}
              className={
                line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : ""
              }
            >
              <Highlight text={line} keyword={props.keyword} />
            </span>
          ))}
        </pre>
      </div>
    );
  return (
    <div className="body">
      <Markdown
        remarkPlugins={[gfm, imageTags]}
        rehypePlugins={props.keyword ? [matches(props.keyword)] : []}
        urlTransform={(url, key) =>
          key === "src" ? url : defaultUrlTransform(url)
        }
        components={{
          table: ({ children }) => (
            <div className="table-scroll">
              <table>{children}</table>
            </div>
          ),
          a: ({ href, children }) =>
            href && /^https?:\/\//i.test(href) ? (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            ) : (
              <span title={href}>{children}</span>
            ),
          img: ({ src, alt }) => (
            <Picture
              id={id}
              line={line}
              src={typeof src === "string" ? src : ""}
              alt={alt || "图片"}
            />
          ),
        }}
      >
        {body}
      </Markdown>
      {Array.from({ length: message.images || 0 }, (_, slot) => (
        <Picture
          key={slot}
          id={id}
          line={line}
          slot={slot}
          alt={"附件 " + (slot + 1)}
        />
      ))}
    </div>
  );
});
/** *********************************** E 富文本阅读 **************************************** */
