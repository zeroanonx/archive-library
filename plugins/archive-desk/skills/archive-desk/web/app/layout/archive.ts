export type Library = {
  clients: string[];
  chooseClients: boolean;
  name: string;
  projects: { path: string; n: number }[];
};
export type Session = {
  alias: string | null;
  pinned: number;
  starred: number;
  snippet: string | null;
  id: string;
  signature: string;
  title: string | null;
  project: string | null;
  branch: string | null;
  archived: string | null;
};
export type Message = {
  line: number;
  time: string | null;
  role: string;
  body: string;
  images?: number;
};

export type Finding = Pick<
  Session,
  "id" | "title" | "alias" | "project" | "archived" | "signature"
>;
export type Candidate = Pick<
  Session,
  "id" | "title" | "project" | "signature"
> & { dismissed: boolean };
type Responses = {
  clients: {
    detected: string[];
    connected: string[];
    pending: boolean;
    // 旧版常驻服务只返回 detected、connected 和 pending。
    method?: "ai" | "local";
    states?: Record<string, keyof typeof clientStates>;
    unknown?: string[];
  };
  candidates: {
    rows: Candidate[];
    errors: number;
  };
  inspect: {
    groups: Finding[][];
    issues: (Finding & { line?: number; token?: string; reason: string })[];
    skipped: number;
  };
  pictures: { line: number; time: string | null; count: number }[] | null;
  overview: Overview;
  library: Library;
  sessions: Session[];
  messages: Message[];
};

/**
 * @api 首次访问后从地址栏移除凭证，仅当前标签页刷新时复用
 * @param route 索引只读接口
 * @param params 搜索条件或会话 ID
 * @param signal 由 React Query 在切换查询或卸载时取消
 * @return 对应接口的数据，失败由页面提供重试
 */
export async function read<T extends keyof Responses>(
  route: T,
  params: Record<string, string>,
  signal: AbortSignal
): Promise<Responses[T]> {
  if (location.hash) {
    sessionStorage.setItem("access", location.hash.slice(1));
    history.replaceState(history.state, "", "/");
  }
  const response = await fetch(
    "/" + route + "?" + new URLSearchParams(params),
    {
      signal,
      headers: { Authorization: "Bearer " + sessionStorage.getItem("access") },
    }
  );
  if (response.status === 403)
    throw Error("凭证已失效，请从启动终端重新打开临时链接。");
  if (!response.ok) throw Error("索引暂时不可用，请检查数据库后刷新。");
  return response.json();
}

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

export type Overview = {
  git_install: boolean;
  directory: string;
  automatic: string[];
  sessions: number;
  messages: number;
  size: number;
  trash: number;
  excluded: string[];
  backups: string[];
  logs: {
    at: string;
    refreshed: number;
    added: number;
    pending: number;
    detail: string;
  }[];
  schedule: { enabled: boolean; loaded: boolean; time: string };
};
export type Operation = {
  images?: { id: string; signature: string; token: string }[];
  projects?: string[];
  clients?: string[];
  source?: string;
  ids?: string[];
  id?: string;
  signature?: string;
  field?: string;
  value?: string | boolean;
  action: string;
  mode?: string;
  accent?: string;
  rows?: Pick<Session, "id" | "signature">[];
  confirm?: string;
  trash?: boolean;
  name?: string;
  enabled?: boolean;
  time?: string;
  project?: string;
};
export type Outcome = {
  message: string;
  failed?: { id: string; reason: string }[];
};

/**
 * @api 仅提交用户选定的 ID 与索引版本，来源路径由服务端解析
 * @param operation 单次管理请求，写操作不自动重试
 * @return 操作结果及逐条失败原因，权限和连接异常交给管理窗口
 */
export async function manage(operation: Operation): Promise<Outcome> {
  const response = await fetch("/manage", {
    method: "POST",
    headers: {
      Authorization: "Bearer " + sessionStorage.getItem("access"),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(operation),
  });
  if (response.status === 403) throw Error("凭证失效，请重新打开归档后台");
  if (!response.headers.get("Content-Type")?.includes("application/json"))
    throw Error("服务不可用，请刷新检查操作结果");
  const result = await response.json();
  if (!response.ok) throw Error(result.message);
  return result;
}

/** @enum 检测只检查来源位置，候选内容在收录时验证 */
export const clientStates = {
  location: "数据目录",
  partial: "归档数据不完整",
  candidate: "有候选文件",
  app: "仅发现应用",
  trace: "仅发现目录",
  unsupported: "格式待适配",
};

/** @constant 新来源按只读方式接入，禁止执行原始会话删除 */
export const readOnlyClients = new Map([
  ["gemini", "Gemini CLI"],
  ["copilot", "GitHub Copilot / VS Code Chat"],
  ["cline", "Cline"],
  ["roo", "Roo Code"],
  ["kiro", "Kiro"],
  ["windsurf", "Windsurf"],
  ["trae", "Trae"],
  ["qoder", "Qoder"],
  ["antigravity", "Antigravity"],
  ["chatgpt", "ChatGPT"],
]);

/** @enum 内置归档来源与界面名称，外部 JSONL 使用导入目录名 */
export const clientNames = new Map([
  ["codex", "Codex"],
  ["cursor", "Cursor"],
  ["claude", "Claude Code"],
  ["workbuddy", "WorkBuddy"],
  ["dsh", "DeepSeek DSH"],
  ["opencode", "OpenCode"],
  ...readOnlyClients,
]);

/**
 * @function 沿用索引的来源前缀，早期 Codex 会话直接存 UUID
 * @param id 归档会话 ID
 * @return 客户端标识
 */
export function clientOf(id: string) {
  const separator = id.indexOf(":");
  return separator < 0 ? "codex" : id.slice(0, separator);
}

/**
 * @api 通过当前标签页凭证下载索引内容，失败由导出按钮展示
 * @param format 单条 md、pdf、json 或全库 zip
 * @param images 有可读原图时打包 ZIP，文件后缀跟随实际响应
 * @param row 全库下载时省略
 */
export async function download(format: string, images: boolean, row?: Session) {
  const params = new URLSearchParams({ format, images: images ? "1" : "0" });
  if (row) params.set("id", row.id);
  const response = await fetch("/export?" + params, {
    headers: { Authorization: "Bearer " + sessionStorage.getItem("access") },
  });
  if (!response.ok)
    throw Error(
      response.status === 409
        ? await response.text()
        : "导出失败，请刷新会话后重试"
    );
  const a = document.createElement("a");
  const url = URL.createObjectURL(await response.blob());
  a.href = url;
  a.download =
    (row
      ? (row.alias || sessionTitle(row.title))
          .replace(/[^\p{L}\p{N}._-]+/gu, "_")
          .slice(0, 48)
      : "ArchiveDesk") +
    "." +
    (response.headers.get("Content-Type")?.startsWith("application/zip")
      ? "zip"
      : format);
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
