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
