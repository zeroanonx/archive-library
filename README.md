<p align="center"><img src="plugins/archive-desk/assets/archive.svg" width="88" alt="Archive Desk"></p>
<h1 align="center">Archive Desk</h1>
<p align="center">把不同 AI 客户端的会话收进同一个本地知识库，按项目找回讨论、补丁和提交线索。</p>
<p align="center">Windows · macOS · Python 3.9+ · SQLite FTS5 · MIT</p>

想找上个月讨论过的登录问题，却记不清在哪个客户端？在网页里选项目，搜索「登录」，再按日期或分支缩小范围。如果想核对当时到底改了哪些文件，可以让已安装插件的 AI 客户端从归档中找出证据，再对照本地 Git 提交。

## 让 AI 安装

把下面这段话发给能在你电脑上执行命令的 AI。如果已经下载了安装包，把文件或本地路径一起发给它。Windows 和 macOS 都用这段提示词。

```text
请在这台电脑上安装 Archive Desk，配置 archive-desk 命令和本地管理网页，并让当前 AI 客户端可以查询归档。
优先使用我提供的安装包，否则从 https://github.com/zeroanonx/archive-library 获取项目。请阅读项目根目录的 INSTALL.md，检查环境并完成安装。
已有知识库请直接复用。首次建库时，先让我确认保存位置和要接入的客户端。历史会话由我手动选择，开启自动收录或定时同步前先问我。
安装后请打开网页，验证命令和客户端是否可用，并告诉我知识库保存在哪里。
```

只想用网页？把第一句改成「请在这台电脑上安装 Archive Desk 的本地管理网页和专属命令，跳过 AI 客户端配置。」已安装的用户可以直接说「帮我打开 Archive Desk」。

**首次使用时你需要决定**把知识库存在哪里、允许读取哪些客户端，以及是否开启每日同步。归档内容以明文保存在本机，建议选择私人、非共享且不自动上传云端的文件夹。

## 常用命令

**Windows 和 macOS 用同一套命令。** 打开 PowerShell 或终端，输入 `archive-desk` 即可打开网页。

| 终端命令                                   | 用途                                                    |
| ------------------------------------------ | ------------------------------------------------------- |
| `archive-desk` 或 `archive-desk open`      | 打开浏览器，已有网页服务会复用                          |
| `archive-desk status`                      | 查看网页服务是否运行                                    |
| `archive-desk close`                       | 停止专属命令启动的网页服务。已打开的标签页请另行关闭    |
| `archive-desk info`                        | 查看知识库配置、数据库是否存在和来源检测结果            |
| `archive-desk sync`                        | 立即同步已接入的来源                                    |
| `archive-desk watch` / `archive-desk stop` | 设置每日零点同步 / 停用定时同步                         |
| `archive-desk mcp --full`                  | 启动完整 MCP stdio 服务，省略 --full 仅开放检索         |
| `archive-desk detect`                      | 检测支持的客户端数据位置，不改变接入范围                |
| `archive-desk update`                      | 检查并安装 GitHub 正式发布版，详见[更新插件](#更新插件) |

关闭标签页不会停止服务，关闭服务也不会停用每日同步。网页仅监听本机 `127.0.0.1` 随机端口，每次启动生成新凭证。不要把带凭证的访问链接发给他人。

## 使用导航

| 我想做什么                          | 从哪里开始                                                                      |
| ----------------------------------- | ------------------------------------------------------------------------------- |
| 第一次用，在 AI 对话里查询          | [复制安装提示词](#让-ai-安装) → [验证安装](#验证安装)                           |
| 用浏览器管理归档，不安装 AI 插件    | [让 AI 安装](#让-ai-安装) → [接入客户端](#客户端检测与接入)                     |
| 导入旧聊天，以后自动收录            | [选择来源和会话](#统一归档) · [导入 JSONL](#导入-jsonl)                         |
| 找消息、整理会话、下载全部 Markdown | [网页使用指南](#网页使用指南)                                                   |
| 清理重复、失效图片或导入失败的会话  | [检查与删除](#检查与删除)                                                       |
| 查需求、文件、行号和 Git 提交       | [按需求检索和定位源码](#按需求检索和定位源码) · [统一 MCP 接入](#统一-mcp-接入) |
| 查看数据位置、备份或迁移            | [数据位置与隐私](#数据位置与隐私)                                               |
| 更新、卸载或处理报错                | [更新与卸载](#更新与卸载) · [常见问题](#常见问题)                               |

## 首次初始化

AI 会检查是否已有知识库。同一台电脑的同一账户只需建一次库。你可以在多个客户端查询同一个库，也可以只接入其中几个客户端的会话。安装查询入口不会自动导入该客户端的全部历史。

### 验证安装

完整 MCP 或本地技能安装后，新开对话，发送「请用 Archive Desk 告诉我知识库的位置和已收录的会话数量，不展示正文」。如果只配置了只读 MCP，请发送「用 archive_search 列出最近三条归档，只返回标题和日期」。如果只安装了网页，打开「更多 → 系统设置」核对知识库位置。新库显示 0 条属于正常情况。

### 收录第一条会话

1. 在首次弹出的「接入客户端」中勾选来源，点击「保存接入范围」。已建库的用户从「更多 → 选择收录 → 管理客户端」进入。
2. 已在 Codex、Cursor 或 OpenCode 内归档的会话，进入「更多 → 同步管理 → 立即同步」读取。其他历史会话在「选择收录」里切换客户端，勾选后点「收录 N 条」。
3. 在会话搜索框输入正文中的一句话，打开结果核对来源和时间。没有可用的历史会话时，也可以用[示例 JSONL](#导入-jsonl)试跑。

## 网页使用指南

桌面左侧选择项目，中间浏览会话，右侧阅读正文。窄屏先点「打开项目目录」。左下角 **更多** 需要点击展开，再次点击、点击空白或按 Esc 收起。菜单末尾的「点个赞吧」会在新标签页打开 [GitHub 仓库](https://github.com/zeroanonx/archive-library)，可自行点 Star。

### 找到并整理会话

- **搜索**　输入标题、自定义名称或正文片段。结果显示匹配摘要，阅读区会高亮关键词，点击向下箭头跳到下一条匹配消息。项目目录的搜索框只过滤项目名或路径。
- **筛选**　项目、客户端、收藏、日期和分支可以组合。网页日期按本地**归档日**计算，包含起止两天。客户端旁的数字随当前筛选变化。需要按消息发送日查找时，用[命令行检索](#按需求检索和定位源码)。
- **阅读**　切换「全部记录」「对话」「代码补丁」。用户在右，助手在左。支持 Markdown 表格、列表、引用、代码和可用的本地图片。点击图片可放大，远程图片只显示链接。补丁记录表示尝试过修改，是否成功需核对代码。
- **整理**　右键会话或点击该行的省略号，选择「重命名」「收藏」「置顶」。清空名称再保存可恢复原标题。标记保存在本地，不改客户端原始标题。列表顶部的批量选择可全选当前结果。
- **外观**　「更多 → 系统设置 → 外观」默认跟随系统，主题色为石墨。可切换浅色、深色和六种主题色。桌面分隔条可拖动或用方向键调整，双击恢复宽度。

| 快捷键    | 操作                                               |
| --------- | -------------------------------------------------- |
| `/`       | 聚焦会话搜索                                       |
| `J` / `K` | 下一条 / 上一条会话                                |
| `F` / `P` | 切换收藏 / 置顶                                    |
| `Esc`     | 收起菜单、关闭弹窗或清空搜索。写入进行中请等待完成 |

### 整理与导出

| 目的         | 操作                                  | 得到什么                                                     |
| ------------ | ------------------------------------- | ------------------------------------------------------------ |
| 保存一条会话 | 会话操作 → 导出会话 → 选择格式        | Markdown 适合阅读，JSON 保留结构，PDF 为文字版               |
| 一键导出全库 | 更多 → 归档工具 → 导出全部 Markdown   | ZIP 内有 `索引.md`，按项目分目录，每条会话一个 Markdown 文件 |
| 以后还原索引 | 更多 → 系统设置 → 索引备份 → 立即备份 | 知识库 `backups/` 目录中的 SQLite 快照                       |

全库导出忽略当前筛选，包含正常索引中的问答和补丁，不含回收站或未收录会话。单条和全库导出默认勾选「包含图片原件」。可读取的本地图片和内嵌附件按原始字节保存在 ZIP 的 `images/` 下，重复图片只存一次。解压后保留目录结构即可离线查看 Markdown。PDF 和 JSON 的原图单独放在包中。缺失、无权读取和远程图片会跳过。单条没有原图或取消勾选时直接下载所选格式。导出文件均为明文。Markdown ZIP 不能直接恢复数据库。PDF 需要启动网页服务的 Python 环境安装 ReportLab，macOS 运行 `python3 -m pip install reportlab`，Windows 运行 `python -m pip install reportlab`，再重启网页服务。

### 检查与删除

在「更多 → 归档工具」运行检查。检测本身不会删除任何记录。

- **重复归档**按角色、顺序及去掉首尾空白后的文本比较，不比较附件。可逐条选择、全选本组或全选所有结果。「每组保留最新一条」只勾选较早归档的副本，时间相同时保留组内第一条。先核对项目、时间、ID 和附件。
- **失效图片**检查本地引用和 Codex 归档附件，跳过远程链接。逐张勾选或全选，再点击「删除失效图片」。只移除归档阅读区和后续导出中的失效图片引用，保留原会话、正文及来源文件。已恢复或会话已变化的图片会跳过。

| 操作           | 对原始会话的影响                                                                         | 如何撤销                        |
| -------------- | ---------------------------------------------------------------------------------------- | ------------------------------- |
| 从候选移除     | 保留来源，暂停收录                                                                       | 选择收录 → 已移除 → 勾选 → 恢复 |
| 移入回收站     | 保留来源，隐藏索引并暂停同步                                                             | 更多 → 回收站 → 勾选 → 还原     |
| 网页取消归档   | 保留对话。Codex 移回 sessions，Cursor 和 OpenCode 清除本地归档标记，其他手动来源停止跟踪 | 在来源重新归档或重新选择收录    |
| 永久删除来源   | 删除未收录候选的本地原始记录，需要输入 `删除来源 N`                                      | 无法通过索引备份还原原始记录    |
| 永久删除含来源 | 删除归档索引和对应本地原始记录，需要输入 `删除 N`                                        | 回收站及索引恢复均不能撤销      |

**永久删除前先退出对应客户端，独立备份来源文件。** 确认词中的 N 是实际条数，例如 `删除 2`。全选不会直接执行操作。批量操作逐条处理，部分失败时先查看失败 ID，只重新核对失败项。中途断电时，跨文件和数据库的操作可能只完成一部分。

Codex 会处理主会话归档文件、线程记录和目录条目。Cursor 会处理工作区记录、会话键、消息键和可识别的转录。OpenCode 依赖本地数据库级联删除。文件型来源及导入项会移除对应文件，包括 `inbox` 中的导入文件。操作不清理项目代码、云端数据、独立子会话、其他缓存或旧备份。

## 添加其他 AI 客户端

例如，想在 OpenCode 或 WorkBuddy 中查询已有归档，可以把下面的客户端名称换成你正在用的工具。

```text
请按 Archive Desk 项目里的 INSTALL.md，为 OpenCode 添加查询入口，复用本机现有知识库。不要改变收录范围或同步设置。完成后验证客户端能否识别 Archive Desk。
```

如果只想把这个客户端的会话收进知识库，直接在网页里[管理客户端](#客户端检测与接入)即可。支持本地 MCP 的客户端可以[接入管理工具或只读检索](#统一-mcp-接入)。

## 客户端检测与接入

「接入客户端」按图标和名称展示 16 个内置来源中检测到或已接入的客户端。上方可勾选接入，下方「待确认的来源」只展示线索。聊天记录中，AI 消息头像和名称也对应原会话的客户端。图标随插件离线提供，不能据此判断应用已安装或会话可读取。

在已加载 Skill 的本机 AI 里说「用 Archive Desk 检测本机 AI 客户端」。当前 AI 能检查本机目录并提交结果时，优先通过完整 MCP 的 `archive_detect_plan` 获取清单，核对后用 `archive_survey` 提交标识。命令行对应 `archive-desk detect --plan` 和 `archive-desk detect --ai`（从标准输入提交）。支持本地 SVG 的对话界面还可以在名称旁显示图标。具体流程见 [宿主优先检测](plugins/archive-desk/skills/archive-desk/SKILL.md#宿主优先检测)。

网页与 `archive-desk detect` 优先使用最近 10 分钟的本机 AI 报告。网页不会主动启动其他 AI 或请求模型 API。报告缺失、不完整或过期时自动改用本机规则，`archive-desk detect --local` 可显式执行本机检测。报告只保存客户端标识和未知候选目录名。仅发现应用、目录或待适配格式的客户端单独列出。检测不读取聊天正文，不改变接入范围，收录时才确认会话可读性。

首次 setup 可在命令末尾加 `--clients codex cursor` 选择来源，传空的 `--clients` 表示暂不接入，省略时新库将在网页提示选择，保存前不读取内置客户端会话。旧库沿用已有收录规则，直到主动保存接入范围。

网页「更多 → 选择收录 → 管理客户端」可重新扫描并保存范围。已收录的会话仍可检索，取消接入将停用该来源自动收录并暂停更新。添加客户端不会把未归档历史自动全部导入。外部 inbox 文件仍按显式导入处理。

候选可勾选或全选后「从候选移除」，保留来源、暂停收录，在「已移除」恢复。永久删除来源需要退出客户端并输入“删除来源 N”。这会修改本地来源数据库或删除对应转录，未收录内容无法从索引备份恢复。操作逐条执行，失败记录需重新核对。

## 统一归档

1. 点击「更多 → 选择收录」，打开客户端下拉框。这里的数量是当前页签里的候选数。主界面显示的是当前筛选下**已入库**的会话数。
2. 在「待收录」搜索项目、标题或 ID。可逐条勾选，也可全选当前客户端的搜索结果。切换客户端、页签或搜索词会清空选择。
3. 勾选后才会显示「收录 N 条」等操作。点击后每批最多 500 条，依次处理。只有标题或缺少正文的会话可能失败，请按失败 ID 核对，或使用「从候选移除」。
4. 需要持续收录新会话时，在「待收录」打开当前客户端的「自动收录」，再到「更多 → 同步管理」设置每日时间。每个客户端单独设置。

除 Codex 外，已接入的内置来源可单独开启自动收录。每次启用记录当前来源位置，在同步时检查新增行或消息条数，新建会话或已有会话追加可识别问答后收录完整历史。仅改标题不会触发。来源截断、覆盖旧行或 Cursor 来源类型切换时可能漏掉变化，可手动勾选补录。关闭开关不取消已收录会话的后续同步。恢复备份时沿用本机当前自动收录开关和位置。定时任务按「同步管理」的时间执行，不是实时监听。

所有客户端使用同一电脑的同一系统账号下的配置和数据库。首次在任意一处初始化即可。从 1.0.x 升级前先停止旧版后台任务，更新全部客户端后再运行新版 `watch`。旧版同步只认识 Codex，会清掉其他来源的索引。请勿新旧混用。

| 来源                               | 入库方式                                          | 读取位置（相对用户主目录）                                                                                                                             |
| ---------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Codex                              | 已归档的主会话                                    | `.codex/archived_sessions`、`state_5.sqlite`                                                                                                           |
| Cursor                             | 原生归档、手动或自动收录                          | `.cursor/projects/*/agent-transcripts`、`~/Library/Application Support/Cursor/User` 或 Windows 的 `%APPDATA%\Cursor\User` 中的工作区和全局 state.vscdb |
| Claude Code                        | 手动或自动收录                                    | `.claude/projects/*/*.jsonl`                                                                                                                           |
| WorkBuddy                          | 手动或自动收录                                    | `.workbuddy-ai/projects/*/*.jsonl`                                                                                                                     |
| DeepSeek DSH                       | 手动或自动收录，排除 delegationDepth 非零的子会话 | `.dsh/sessions/*/*/session.*.jsonl.zstd`                                                                                                               |
| OpenCode                           | 主会话原生归档、手动或自动收录                    | `.local/share/opencode/opencode.db`                                                                                                                    |
| Gemini CLI                         | 手动或自动收录                                    | `.gemini/tmp/*/chats/session-*.json` 和 JSONL                                                                                                          |
| GitHub Copilot / VS Code Chat      | 手动或自动收录                                    | `.copilot/session-state/*/events.jsonl`、Code 工作区 chatSessions 和 emptyWindowChatSessions，可能含其他 VS Code 聊天提供方                            |
| Cline、Roo Code                    | 手动或自动收录                                    | 客户端任务目录及编辑器扩展 globalStorage 下的 api_conversation_history.json                                                                            |
| Kiro                               | 手动或自动收录                                    | Kiro 的 kiro.kiroagent 下的 .chat、sessions/\*.json                                                                                                    |
| ChatGPT                            | 应用检测，导出后接入                              | 用 adapt 转换 conversations.json 的当前分支                                                                                                            |
| Windsurf、Trae、Qoder、Antigravity | 应用或数据痕迹检测，导出后接入                    | 暂不直接解析私有数据库或二进制内容                                                                                                                     |
| 其他工具                           | 手动放入导出文件                                  | 知识库下的 `inbox/<来源>/<会话ID>.jsonl`                                                                                                               |

表中从 Gemini CLI 到 Antigravity 的十个来源只读，允许取消收录、移入回收站，不支持永久删除原始会话。客户端归档条数与检测状态分开统计。

### 适配导出的对话

仅对用户选定的导出文件运行。自定义单会话 JSON 映射示例为 `{"messages":"history","role":"author.role","content":"text","user":"human","assistant":"bot"}`，顶层数组或 JSONL 将 messages 设为空字符串。AI 可按结构生成这份文件。映射只支持字段路径和角色值，不执行脚本。

```sh
archive-desk adapt --source mybot --input demo.json --inspect
archive-desk adapt --source mybot --input demo.json --mapping fields.json
archive-desk adapt --source chatgpt --input conversations.json
```

默认只分析结构或试解析。核对条数并确认导入后，给试解析命令追加 `--enable`。转换结果不会覆盖已有文件。十个新增客户端使用库内 `exports/<标识>/` 下的标准问答文件，需在管理客户端中勾选后收录。其他工具使用 `inbox/<标识>/`，下次同步直接收录。转换只针对指定的导出快照，不会跟踪原始导出文件。

**命令行用户**可在任意目录运行。先确认已接入示例来源 Claude Code。`sessions` 列出可发现记录，含已选择的记录，和网页「待收录」的范围不同。

```sh
archive-desk sessions --source claude --limit 10
# 把示例 ID 换成上一步返回的完整 id
archive-desk archive --id "claude:example"
archive-desk search 分页
archive-desk search 分页 --source claude
```

手动选择将持续跟踪该会话的新消息，直到取消。命令行 `archive-desk unarchive --id "claude:example"` 只取消手动跟踪，不改变来源的归档状态。原生已归档会话仍会同步。来源缺失时保留上次快照并报告 pending。只有标题、缺少正文或采用未知格式的候选可能无法导入。时间缺失的消息可全文搜索，不参与日期筛选。数据库记录的 line 是序号，JSONL 的 line 是解压后行号。Cursor 无归档时间时使用首次检测时间。

## 导入 JSONL

先完成[首次初始化](#首次初始化)。例如在知识库内创建 `inbox/mytool/meeting.jsonl`，内容为 UTF-8，每行一条消息：

```jsonl
{"role":"user","content":"分页如何实现？","timestamp":"2026-04-20T10:00:00+08:00","project":"demo"}
{"role":"assistant","content":"查询参数使用 page 和 size。","timestamp":"2026-04-20T10:01:00+08:00","project":"demo"}
```

来源使用小写英文字母开头，可含数字、下划线和短横线，不能与内置来源重名。执行下方命令，应查到 `mytool:meeting`。

```sh
archive-desk sync
archive-desk search 分页 --source mytool
```

文件修改时间作为归档时间。移走该文件并保留 inbox 目录，下次同步会移除对应索引。请保留原始备份。

## 按需求检索和定位源码

**先选查询方式。** 想找某句话，用网页搜索或 `search 分页`。想回顾某个需求怎么做的，在 AI 客户端直接问「上次做信息变更改了什么？请列出项目、日期、原始对话和文件证据」，或用下面的 `--question`。网页搜索框使用关键词匹配。

### AI 会读多少内容

例如问「 H5 信息变更改了什么？请给出文件和行号」，AI 先按项目和业务词查需求摘要，再对相关结果取证。需要核实具体实现时才读取原文片段、核对本机 Git 提交。归档行号用于找回对话，源码行号要结合文件路径和提交版本查看。

- `total` 统计全部命中，需求摘要会先去重。单次返回的 `tasks` 由 `limit` 控制，命令行默认 6 条，MCP 的 `archive_search` 默认 5 条、每次最多 20 条。
- `skip` 跳过同一结果内的片段，不能用来翻到下一页摘要。命中较多时，可按项目、日期或客户端拆分查询。
- 默认每条结果最多取 3 个片段。多轮取证仍会累积上下文，若只需概览，可以要求 AI「先列改动摘要和出处，暂不展开原文」。

### 按关键词和日期查找

日期按本地**消息日**筛选，包含首尾，缺少时间的消息不会命中日期范围。`--recent` 按归档时间排序。

```sh
archive-desk search --recent --limit 5 --excerpts 0
archive-desk search 分页 查询 --project demo --source mytool --start 2026-04-01 --end 2026-04-30
archive-desk search --id mytool:meeting --line 2 --offset 0
```

多个词可分别出现在同一条会话中。`--limit` 控制结果条数，`--excerpts` 控制每条结果的片段数，`--skip` 跳过片段。`--line` 每次最多取 5,000 个字符，长消息增加 `--offset` 继续读取。文件按解压后行号定位，数据库按记录序号定位。

### 从需求摘要追到原文

首次使用需求检索时可以运行 `index`，只对现有 SQLite 快照建索引，无需重新导入原始对话。新版同步及 CLI 的问题查询也会更新索引。后台用户需要按更新说明刷新后台脚本。使用带 FTS5 的 SQLite，全程本机处理。

```sh
archive-desk index
archive-desk alias demo 示例H5 示例移动端
archive-desk search --question "示例 H5 分页如何实现"
```

选中一条摘要，把下方示例替换为该条的 `id` 和 `first`。读取原文时，`line` 使用证据中的归档位置。不要把源码行号填入此处。

```sh
archive-desk search --question "示例 H5 分页如何实现" --stage evidence --id mytool:meeting --turn 1
archive-desk search --id mytool:meeting --line 2
```

- `alias` 的第一个参数是项目路径或可区分项目的目录名，后续参数替换该项目的别名，省略则清空。别名按库保存，忽略大小写和空格，优先较长匹配。原始关键词查询也支持 `--project 别名`。
- `--question` 按用户请求拆分，合并连续指令和简短确认，抽取问题、回答摘要与归档范围。检索在本机完成，会结合上下文查找相关代码和同义词。分段和同义词匹配可能遗漏上下文，精确排查仍可使用原有会话级关键词查询。
- `direct` 是直接提及，`related` 是相关候选，`reference` 是可能的参考页面。重复摘要与词项在同项目内合并。证据层提供正文片段、文件引用、提交线索。补丁尝试不证明修改成功。文件的 line 为归档中明确引用的源码行，evidence_line 为出处。
- `--question` 不能与普通关键词、`--line` 或 `--recent` 混用。查询无结果时先减少项目和日期限制。

### 核对本地 Git 提交

核实本地 Git 仓库后，先按提交信息和提交日期查找非合并提交，再按哈希读取文本差异的文件和行号。完整 MCP 使用 archive_source，仓库参数为本机绝对路径。

```sh
archive-desk source --repo "/替换为你的项目根目录" --keyword 信息变更 --start 2026-11-01 --end 2026-11-30
# 从返回的 commits 中选择一条，把示例值换成它的 commit
archive-desk source --repo "/替换为你的项目根目录" --commit abcdef1
```

`line` 对应提交版本，`old_line` 对应父版本，纯删除的 `line` 为空。行号是每段差异的起点，配合 added、removed 读取。二进制和纯权限变更没有文本行定位。

## 统一 MCP 接入

> 请为当前客户端接入 Archive Desk 的完整本地 MCP，保留其他服务。用 tools/list 和 archive_info 检查连接，已建库时再调用 archive_overview。未建库时先展示预设，不改动现有数据。

插件自带 Codex 的 `.mcp.json` 和通用 `mcp.json`，使用同一套 stdio 服务。已经加载插件的客户端先检查工具列表，避免重复注册。独立客户端可用以下配置。Windows 使用可执行的 Python 绝对路径，脚本和同目录模块要来自同一版本。

```json
{
  "mcpServers": {
    "archive-desk": {
      "command": "/absolute/path/to/python3",
      "args": [
        "-X",
        "utf8",
        "/absolute/path/archive-library/plugins/archive-desk/skills/archive-desk/scripts/mcp_server.py",
        "--full"
      ]
    }
  }
}
```

已注册专属命令时也可用 `archive-desk mcp --full`。仅向受信任的本机客户端开放完整模式。只需要查询时省略 `--full`，现有只读配置继续有效。不要把本地服务转发到公网。

采用 JSON-RPC 2.0 和 MCP stdio。客户端以 initialize 协商版本，通过 tools/list 获取工具、参数约束和读写标记，再以 tools/call 调用。工具名统一为 `archive_` 加下表名称。常规结果同时提供 structuredContent 与兼容的 JSON 文本，图片返回 MCP 图片内容。工具出错查看 isError 和具体失败项。

| 功能                   | 工具后缀                                                                              |
| ---------------------- | ------------------------------------------------------------------------------------- |
| 初始化、来源检测与接入 | info、setup、detect_plan、survey、detect、clients、connect、automatic                 |
| 候选、收录和归档       | candidates、discover、collect、select、unselect、unarchive、dismiss、reinstate、purge |
| 查询、源码和附件       | search、sessions、messages、library、source、pictures、picture、inspect               |
| 整理和项目管理         | label、trash、recover、delete、aliases、alias、exclude、include                       |
| 导入、导出             | adapt、import、export                                                                 |
| 同步、备份与恢复       | overview、sync、index、schedule、backup、restore                                      |
| 网页和插件             | web_open、web_status、web_close、open_directory、appearance、set_appearance、update   |

**使用说明**

- 检测优先由当前 AI 完成。用 archive_detect_plan 取得规范，通过 archive_survey 提交。只有本地 MCP 且没有文件工具时用 archive_detect 的 local=true。
- 修改接入范围前先用 archive_clients 查看现有选择，archive_connect 要传完整保留名单，遗漏的来源会停止同步并关闭自动收录。
- 先用 archive_sessions 或 archive_candidates 核对对象。指定记录时沿用返回的 id 和 signature。分批查询可传 skip、limit。archive_unselect 只停止手动跟踪，archive_unarchive 可能修改原生归档。
- setup、import、unarchive、delete、purge、restore、update 首次调用只预览。确认对象和影响后在同一 MCP 连接重传相同参数，并附上返回的 token 和 confirm。凭据一次有效，五分钟过期。客户端负责取得用户授权，服务端校验参数、当前库和确认凭据。永久删除会影响本机来源，普通整理请使用回收站。
- archive_adapt 可通过 fields 直接传字段映射。archive_export 将文件写入库内 downloads 目录并返回路径。外观设置保存在当前系统用户的 Archive Desk 配置目录，刷新网页后应用。旧浏览器 Cookie 在第一次共享设置前继续生效。

## 配置只读 MCP

> 请为当前客户端配置 Archive Desk 的本地只读 MCP，使用本机已有知识库和脚本。保留其他 MCP 服务，并验证能否调用 archive_search。

<details>
<summary>查看手动配置示例</summary>

Windows 在下面的环境检查中将 `python3` 换为 `python`。JSON 中的绝对路径可使用正斜杠，例如 `C:/Users/姓名/archive-library`。

先完成[首次初始化](#首次初始化)。如果客户端支持本地 stdio MCP，可以让 AI 查找 Python 和已安装的 `scripts/mcp_server.py` 的绝对路径并配置。以下示例假设源码在用户主目录下的 archive-library 中。

```sh
python3 -c 'import sys; print(sys.executable)'
echo "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/mcp_server.py"
```

对于使用 `mcpServers` 配置的客户端，将下方 `command` 和 `args` 中的路径分别替换为上面两行输出。已有其他服务时，只合并 `archive-desk` 这一项。采用表单配置的客户端选择 stdio，命令填 Python 路径，参数填脚本路径。

仅向信任的客户端开放，授权后它可以检索所有已收录来源。只读模式只提供 `archive_search`，读取最新已同步快照，不接受任意文件路径。可传 words、source、project、id、start、end、limit（最多 20）、skip。业务问题用 question 代替 words。先取摘要，再携带同一 question、stage="evidence"、id 和 turn（即 first）取证。只传 id、line 和可选 offset 读取原文。旧库请先用 CLI 的 index 建索引。

```json
{
  "mcpServers": {
    "archive-desk": {
      "command": "/absolute/path/to/python3",
      "args": [
        "/absolute/path/archive-library/plugins/archive-desk/skills/archive-desk/scripts/mcp_server.py"
      ]
    }
  }
}
```

保存并重启客户端，确认工具列表出现 `archive_search`，再发送「用 archive_search 列出最近三条归档」。只读模式不负责刷新。完整模式可调用 archive_sync。未开启后台时，在终端手动执行下方命令更新索引。

```sh
archive-desk sync
```

</details>

## 查询示例

| 你可以问                               | 查询范围                 |
| -------------------------------------- | ------------------------ |
| 最近归档了什么？                       | 按归档时间查看           |
| 上个月 demo 项目的搜索功能是怎么改的？ | 按项目和本地消息日期筛选 |
| 继续看这个会话里的补丁和测试结果       | 在同一会话中定位原始行号 |

多个关键词可以分别出现在同一会话的不同消息中。索引排除子任务、进度消息和大部分工具输出，无法还原每次文件改动。

## 同步与备份

| 操作                                               | 什么时候读取来源                                                                                                     |
| -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| 网页刷新、搜索、MCP 查询                           | 读取已入库的快照。刷新列表不会扫描新会话                                                                             |
| 更多 → 同步管理 → 立即同步，或 `archive-desk sync` | 现在扫描已接入来源，更新索引                                                                                         |
| 每日自动同步                                       | 通过 macOS 登录代理或 Windows 任务计划程序定时扫描，需用户已登录，网页可以关闭。默认本地时间 00:00，可在同步管理调整 |
| 命令行 `archive-desk search`                       | 有定时任务配置时读取快照，没有时先同步。需要立即看到最新记录可先执行 `sync`                                          |
| 命令行 `archive-desk index`                        | 从现有 SQLite 快照建立或更新需求检索索引，不读取原始会话                                                             |

修改时间或开关后点击「保存计划」。命令行 `watch` 会按默认的 00:00 重新安装任务，`stop` 关闭定时同步。

同步日志显示最近 30 次记录，每次最多列出前 20 个待处理问题。命令行结果中的 `added` 是新增数，`refreshed` 包含新增和更新，`indexed` 是现有会话总数，`pending` 列出尚需处理的来源问题。

**排除项目**　在「更多 → 系统设置」中搜索并选择项目，可以全选当前结果。排除会跳过后续新增与更新，已有索引仍可查询。要恢复跟踪，在已排除项目列表中选择并移出，再同步。

**恢复备份**　在「系统设置 → 索引备份」中找到备份，选择「恢复」并输入 `恢复`。系统先备份当前库，再恢复会话、回收站、手动选择和排除列表。备份包含的收藏、置顶、会话名称和项目别名也会恢复。保留当前永久删除标记、接入范围、候选移除状态和自动收录进度。恢复不会改写客户端原始文件。

## 数据位置与隐私

「更多 → 系统设置 → 知识库位置」显示当前绝对路径，点击整行可在访达或文件资源管理器中打开。命令行也可通过 `archive-desk info` 查看 `directory`。

| 位置                                                           | 保存内容                                                         |
| -------------------------------------------------------------- | ---------------------------------------------------------------- |
| 知识库目录下的 `archive-desk.sqlite3`                          | 本地明文索引、问答、补丁、项目路径、整理标记和检索数据           |
| 知识库目录下的 `inbox/`、`backups/`                            | 自行放入的导入文件和明文索引备份                                 |
| Windows `%LOCALAPPDATA%\ArchiveDesk\library.json`              | 当前库名和目录。同目录保存计划配置、同步脚本和服务控制文件       |
| macOS `~/Library/Application Support/ArchiveDesk/library.json` | 当前库名和目录。上级文件夹还存放后台脚本副本、日志和服务控制文件 |
| `~/Library/LaunchAgents/local.archive-desk.sync.plist`         | 每日同步配置，关闭后台时移除                                     |

**迁移前**关闭网页服务和每日同步，另行备份完整知识库目录和需要保留的原始资料。只改 `setup` 的目录不会搬运旧库。要保留手动选择及导入文件，复制整个库到新位置后，再用原库名和新绝对路径执行 `setup`，省略 `--clients` 保留已有接入设置。核对数量后再恢复定时任务。旧库不会自动删除。

索引和检索在本地执行。网页写操作校验本机来源与访问凭证。主动打开外部图片、GitHub 链接或检查更新会访问网络。通过 AI 客户端查询时，返回的片段会进入该客户端的对话。只向信任的客户端授权 MCP，分享导出文件前检查敏感信息。旧备份可能仍包含后来删除的文本。

## 更新与卸载

### 更新插件

每次调用完整插件工具都会向 GitHub 查询正式版版本号，仅请求公开发布信息，不发送会话或项目内容。有新版时提示，检查失败仍可继续使用。独立只读 MCP 保持离线。可用 `archive-desk check-update` 单独检查，安装仍需主动确认。

解压包用户请下载新版整包，关闭网页服务并停用定时同步后替换程序文件，再重新启用原计划。只有 Git 源码安装支持在线更新。

在终端运行 `archive-desk update`，或在「更多 → 系统设置 → 插件更新」点击「检查并更新」。使用本机 Git 仓库和原有 Node.js、pnpm 环境，从 zeroanonx/archive-library 的 GitHub 最新正式 Release 获取与插件清单版本一致的标签。仅支持 origin 指向该仓库的 HTTPS 地址、main 分支、干净工作区和可快进的发布历史。无正式版时不会改用开发分支。

构建在临时检出目录执行，通过后才快进代码、安装页面、更新已有 Codex 插件缓存和同步脚本。安装期间不要编辑仓库。安装步骤涉及多个目录，若磁盘或权限错误导致部分完成，请核对源码、缓存和同步脚本版本。更新成功后运行 `archive-desk close`、`archive-desk open`，重启 Codex。独立安装包需重新打包。

### 卸载

可以直接告诉 AI「请只移除当前客户端的 Archive Desk 查询入口，保留其他客户端、知识库和所有原始会话」。若要卸载整套程序，先关闭每日同步和网页服务。卸载程序与删除数据是两件事，请保留知识库目录和配置。

## 常见问题

| 现象                                | 建议检查                                                                                                                                                                                                                                                            |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 客户端显示 0，但我使用过它          | 清空搜索、项目、日期、分支与收藏筛选。打开「更多 → 选择收录 → 管理客户端」重新检测并保存，核对候选列表和排除项目。检测只认已支持的数据位置                                                                                                                          |
| Codex 没出现在手动收录列表          | 先在 Codex 归档主会话，再同步。自定义数据目录时检查 `CODEX_HOME`。关闭窗口不会归档                                                                                                                                                                                  |
| 自动收录没有导入所有历史            | 开启前的历史需要手选，或等该会话有新问答后再同步。若日志有待处理项，请检查正文是否存在及文件权限                                                                                                                                                                    |
| 来源已变化或旧索引需要更新          | 先退出来源客户端，正常会话直接同步，回收站会话先还原再同步。重新检测并核对 ID，多个 Cursor 工作区引用同一会话时不要强行删除                                                                                                                                         |
| 找不到图片                          | 检查本机文件、原始归档及路径权限。远程图片默认不加载，导出后请先解压并保留 images 目录                                                                                                                                                                              |
| 缺少 zstd 或 FTS5                   | 运行 `zstd --version` 检查解压工具。请使用带 SQLite FTS5 的 Python 发行版，更换 Python 后重新启用后台                                                                                                                                                               |
| 网页打不开或提示凭证失效            | 先运行 `archive-desk close`，再运行 `archive-desk open`。若缺少网页文件，把报错和安装路径发给安装时的 AI，请它按 [INSTALL.md](INSTALL.md) 修复。不要复用旧访问链接                                                                                                  |
| 定时任务未运行                      | Windows 在任务计划程序中查看 `ArchiveDesk-` 开头的任务及 `%LOCALAPPDATA%\ArchiveDesk\sync.err`。macOS 查看同步日志和 `~/Library/Application Support/ArchiveDesk/sync.err`。执行 `launchctl print gui/$(id -u)/local.archive-desk.sync` 查看退出码。任务空闲时不常驻 |
| 更新被拒绝                          | 检查仓库来源、分支及 `git status --short`。先保留本地改动，工作区干净后再试。没有正式 Release 时不会自动改装开发版                                                                                                                                                  |
| 新版脚本找不到 retrieval 或 history | 重新安装完整的同一版本，更新独立技能包。定时同步用户重新保存每日设置以刷新脚本副本                                                                                                                                                                                  |
| 找不到 Codex 插件                   | 用 `codex plugin marketplace list` 核对市场来源。已使用同名本地市场时先核对路径                                                                                                                                                                                     |

[版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE) · [在 GitHub 上点 Star](https://github.com/zeroanonx/archive-library)
