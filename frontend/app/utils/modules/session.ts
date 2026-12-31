/**
 * @function 列表和标题省略工具自动插入的路径，详情保留原文
 * @param title 索引返回的标题片段，可能截在附件路径中间
 * @param shortenId 浏览会话时简写纯哈希，搜索时保留全文供高亮
 * @return 用于快速浏览的标题
 */
export function sessionTitle(title: string | null, shortenId = false) {
  const text = title
    ?.split(/# My request:\s*/)
    .pop()
    ?.trim();
  if (!text) return "未命名会话";
  if (shortenId && /^[a-f0-9]{32}$/i.test(text)) {
    return `会话 · ${text.slice(0, 8)}…${text.slice(-4)}`;
  }
  if (text.startsWith("# Files mentioned by the user:")) {
    return (
      text
        .match(/## ([^:\n]+)/)?.[1]
        ?.replace(/^codex-clipboard-(.{8}).*$/, "截图附件 · $1") || "附件会话"
    );
  }
  return text
    .replace(/\[\$([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/(?:[a-z]:)?[\\/]Users[\\/][^\s]+[\\/]/gi, "");
}

/**
 * @function 沿用索引的来源前缀，早期 Codex 会话直接存 UUID
 * @param id 归档会话 ID
 * @return 客户端标识
 */
export function clientOf(id: string) {
  const separator = id.indexOf(":");
  return separator < 0 ? "codex" : id.slice(0, separator);
}
