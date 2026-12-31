/**
 * @function 列表和标题省略工具自动插入的路径，详情保留原文
 * @param title 索引返回的标题片段，可能截在附件路径中间
 * @return 用于快速浏览的标题
 */
export function sessionTitle(title: string | null) {
  const text = title
    ?.split(/# My request:\s*/)
    .pop()
    ?.trim();
  if (!text) return "未命名会话";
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
