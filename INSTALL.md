# Archive Desk 安装指引（供本机 AI 执行）

用户只需发送 [README 中的安装提示词](README.md#让-ai-安装)。按用户要求选择网页、命令和客户端入口，逐项验证。不要让用户逐条执行以下步骤。

## 确认来源和已有安装

1. 检查当前系统、终端权限和已有 `archive-desk` 的实际路径。优先使用用户提供的本地目录或压缩包。没有本地副本时，从 https://github.com/zeroanonx/archive-library 获取项目，确认版本包含所需文件。若已有安装，先核实版本和库配置。独立安装可使用 GitHub 正式版附件 `archive-desk.zip`，包含构建好的管理网页，保留完整目录结构即可在线更新。使用 Git 安装时保留官方 HTTPS origin 和 main 分支。安装请求不代表授权升级、覆盖或清理已有文件。
2. 把程序保存在当前用户的固定私人目录，避开临时目录、同步盘和个人知识库。仓库内技能目录是 `plugins/archive-desk/skills/archive-desk`，独立包可通过同级的 `SKILL.md` 和 `scripts/desk.py` 定位。保留同一版本的所有 Python 模块。找不到所需入口时说明缺少的文件，不要假设线上版本与本地相同。
3. 检查 macOS 的 `python3` 或 Windows 的 `python`，要求 Python 3.9+。在内存 SQLite 中执行 `CREATE VIRTUAL TABLE t USING fts5(x)` 验证 FTS5。读取压缩来源需要 zstd，导出 PDF 需要同一 Python 环境的 ReportLab。只在需要时安装相应依赖。涉及管理员权限时先说明原因并等待用户授权。

## 注册命令和网页

- macOS 确保 `scripts/archive-desk` 可执行，在用户 PATH 中的私人可执行目录创建指向它的符号链接。可选 `~/.local/bin`。若需要补充 PATH，检查当前 shell 的启动文件，避免重复写入和覆盖原配置。
- Windows 确认 `scripts/archive-desk.cmd` 和同目录的 `archive-desk` 都存在，将 scripts 绝对路径加入当前用户的 Path，保留原有条目，同步当前进程环境。避免修改系统级 Path。
- 已有 `web/out/index.html` 和 `web/out/_next/static` 时直接使用。从源码构建需同时保留插件根目录的 `assets/archive.svg` 和技能目录的 `assets/clients/`。只有用户需要网页且缺少构建结果时，才在含 `package.json` 和锁文件的 web 目录使用 Node.js 20.9+、pnpm，依次执行 `pnpm install --frozen-lockfile` 和 `pnpm build`。精简包缺源码时获取对应完整版本。日常启动只用专属命令。

## 添加对话入口

对支持本机 stdio MCP 的客户端，先检查是否已经载入 Archive Desk 工具。插件安装包保留根目录 mcp.json、.mcp.json 及 .codex-plugin/plugin.json。按[统一 MCP 接入](README.md#统一-mcp-接入)配置当前 Python 及 mcp_server.py 绝对路径。按默认安装提示词配置完整管理模式，启动参数包含 `--full`。用户明确只需检索时保持只读。不要擅自扩大已有只读授权。用 `initialize` 和 `tools/list` 核对实际能力。

- 完整模式调用 `archive_info` 检查配置，确认工具列表包含 `archive_setup`、`archive_sessions` 和 `archive_sync`。验收时无需执行写操作。
- 只读模式仅有 `archive_search`。已有库可传 `{"recent":true,"limit":1,"excerpts":0}` 验证读取，空库允许返回空列表。未建库时只验收工具注册，建库后再测试读取。

只安装用户指定的客户端。安装查询入口和接入会话数据是两个独立选择。

- Codex 先检查 `codex plugin --help` 和 `codex plugin marketplace list`。已有同名市场先核对来源。使用 GitHub 版本时可通过 `codex plugin marketplace add zeroanonx/archive-library` 添加市场，再用 `codex plugin add archive-desk@archive-library` 安装。只有含市场清单的完整本地仓库才适合作为本地市场。不要把普通网页 ZIP 当作市场。
- 其他客户端优先使用其已配置的用户级技能目录。常见位置如下，均相对当前用户主目录。把技能目录链接到目标目录下的 `archive-desk`，不支持链接时复制完整技能目录，保留 `assets/clients/` 下的图标和许可文件。确认目标下直接存在 `SKILL.md` 和 `scripts/desk.py`，不要覆盖已有同名安装。

| 客户端 | 技能目录 |
| --- | --- |
| Cursor | `.cursor/skills` |
| Claude Code | `.claude/skills` |
| DeepSeek DSH | `.dsh/skills` |
| OpenCode | `.config/opencode/skills` |
| WorkBuddy | `.workbuddy-ai/skills` |

WorkBuddy 需要上传时，打包根级 `SKILL.md`、`scripts/*.py`、`scripts/archive-desk` 和 `scripts/archive-desk.cmd`，需要网页时附带上文的静态文件。只打包程序，排除个人配置、数据库和会话。若客户端要求用户手动上传，提供包的位置和「技能 → 添加技能 → 上传技能」入口。仅需检索的客户端可按 [只读 MCP 说明](README.md#配置只读-mcp) 配置。

## 建库和验收

1. 先按 [Skill 的宿主优先检测](plugins/archive-desk/skills/archive-desk/SKILL.md#宿主优先检测) 核对当前 AI 的本机文件与终端能力。有能力时用 `archive_detect_plan` 获取清单，由 AI 检测后通过 `archive_survey` 回传。无法完整检查本机时用 `archive_detect` 并传 `local=true`。没有对应 MCP 工具时，命令行入口分别为 `archive-desk detect --plan`、`archive-desk detect --ai` 和 `archive-desk detect --local`。再用 `archive-desk info` 检查配置。已有库直接复用，保留接入和同步设置。若配置存在但数据库缺失，先帮助核对原目录，避免创建空库掩盖问题。
2. 只有 `setup_required: true` 时才新建。说明内容以明文保存，与用户确认库名及私人绝对路径。使用 `archive-desk setup --name "库名" --directory "绝对路径"`，替换为实际值。新库默认省略 `--clients` 让用户在网页选择。仅当用户明确指定来源时才传相应标识。确认接入前说明新增来源会立即收录一次全部可读历史（含未归档）。不要额外执行批量导入、删除来源或擅自开启后续自动收录和定时同步。
3. 需要每日同步且用户确认后才用 `archive-desk watch` 设置每日零点任务，其他时间在网页设置。核对系统实际加载情况。自动收录是单独的客户端开关。
4. 在新的终端环境确认命令可用，复查 `archive-desk info`。需要网页时执行 `archive-desk open` 和 `archive-desk status`，确认页面可以访问，不在聊天中回显带凭证的 URL。若安装了对话入口，验证客户端能加载技能，需重启时说明待验证项。最后报告安装位置、知识库位置、网页及客户端状态和仍需用户完成的步骤。
