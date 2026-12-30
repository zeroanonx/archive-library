<p align="center"><img src="plugins/archive-desk/assets/archive.svg" width="100" alt="archive-desk"></p>
<h1 align="center">archive-desk</h1>
<p align="center">一个本地知识库，跨 AI 工具找回需求、修改记录和对话。</p>
<p align="center">macOS · Python 3.9+ · SQLite · MIT</p>

想在 Cursor 里找回上个月用 Claude Code 讨论过的方案？先把会话收进本机知识库，再从任意已接入的客户端搜索。**同一台 Mac、同一个系统账号只需初始化一次**。每位使用者都在自己的电脑上建库，安装包不含他人的会话。

## 选一种安装方式

| 你使用的工具 | 从这里开始 | 可以做什么 |
| --- | --- | --- |
| Codex | [安装 Codex 插件](#安装-codex-插件) | 初始化、同步、归档管理和检索 |
| Cursor、Claude Code、DeepSeek DSH、OpenCode | [安装通用 Skill](#安装通用-skill) | 在对话里选择会话、归档和检索 |
| WorkBuddy | [上传技能包](#workbuddy-上传技能包) 或安装通用 Skill | 手动选择会话、归档和检索 |
| 其他支持本地 stdio MCP 的客户端 | [配置只读 MCP](#配置只读-mcp) | 检索已有索引 |
| 其他能导出聊天记录的工具 | [导入 JSONL](#导入-jsonl) | 将导出文件纳入同一个库 |

**运行环境**为 macOS 和 Python 3.9 或更高版本。打开「终端」运行 `python3 --version` 检查。读取 DSH 和压缩的 Codex 记录还需要 `zstd`。若已安装 Homebrew，可运行 `brew install zstd`。除 Codex 插件外，其他方式都不需要安装 Codex。

**隐私提醒**：索引以明文保存对话、项目路径和部分补丁。请选择私人、非共享、未同步到云端的目录。只分享程序和本文档，不要发送知识库、原始会话或自己的配置文件。

### 安装 Codex 插件

先运行 `codex plugin --help` 确认本机 CLI 支持插件，然后执行：

```sh
codex plugin marketplace add zeroanonx/archive-library
codex plugin add archive-desk@archive-library
```

重启 Codex，在新对话中选择 `@archive-desk`，继续[首次初始化](#首次初始化)。只用 Codex 可以跳过下方其他安装方式。

### 安装通用 Skill

**第一步，下载一次源码。** 安装了 Git 的用户可直接运行：

```sh
git clone https://github.com/zeroanonx/archive-library.git "$HOME/archive-library"
```

没有 Git 可以[下载仓库 ZIP](https://github.com/zeroanonx/archive-library/archive/refs/heads/main.zip)，解压后将含有 `plugins` 的文件夹重命名为 `archive-library`，放到个人主目录下。已有仓库的用户不用重复下载。以下命令假设仓库位于 `~/archive-library`，其他位置请相应修改。

**第二步，只选你使用的客户端。** 每个代码块均可单独执行。命令会创建指向同一份源码的符号链接，移动或删除源码会使链接失效。若已存在同名技能，请先检查它的来源，避免重复安装。

#### Cursor

```sh
mkdir -p "$HOME/.cursor/skills"
skill="$HOME/archive-library/plugins/archive-desk/skills/archive-desk"
target="$HOME/.cursor/skills/archive-desk"
if [ -d "$skill" ] && [ ! -e "$target" ] && [ ! -L "$target" ]; then
  ln -s "$skill" "$target"
else
  echo "请检查源码路径或已有技能 $target"
fi
```

#### Claude Code

```sh
mkdir -p "$HOME/.claude/skills"
skill="$HOME/archive-library/plugins/archive-desk/skills/archive-desk"
target="$HOME/.claude/skills/archive-desk"
if [ -d "$skill" ] && [ ! -e "$target" ] && [ ! -L "$target" ]; then
  ln -s "$skill" "$target"
else
  echo "请检查源码路径或已有技能 $target"
fi
```

#### DeepSeek DSH

```sh
mkdir -p "$HOME/.dsh/skills"
skill="$HOME/archive-library/plugins/archive-desk/skills/archive-desk"
target="$HOME/.dsh/skills/archive-desk"
if [ -d "$skill" ] && [ ! -e "$target" ] && [ ! -L "$target" ]; then
  ln -s "$skill" "$target"
else
  echo "请检查源码路径或已有技能 $target"
fi
```

#### OpenCode

```sh
mkdir -p "$HOME/.config/opencode/skills"
skill="$HOME/archive-library/plugins/archive-desk/skills/archive-desk"
target="$HOME/.config/opencode/skills/archive-desk"
if [ -d "$skill" ] && [ ! -e "$target" ] && [ ! -L "$target" ]; then
  ln -s "$skill" "$target"
else
  echo "请检查源码路径或已有技能 $target"
fi
```

#### WorkBuddy 本地目录

```sh
mkdir -p "$HOME/.workbuddy-ai/skills"
skill="$HOME/archive-library/plugins/archive-desk/skills/archive-desk"
target="$HOME/.workbuddy-ai/skills/archive-desk"
if [ -d "$skill" ] && [ ! -e "$target" ] && [ ! -L "$target" ]; then
  ln -s "$skill" "$target"
else
  echo "请检查源码路径或已有技能 $target"
fi
```

**第三步，重新启动客户端并打开新对话。** 发送「使用 archive-desk 查看知识库状态」。如果客户端没有识别技能，请检查技能目录下能否直接看到 `SKILL.md` 和 `scripts/`。支持上传的客户端也可使用下方的技能包。版本和权限可能影响客户端能否加载本地链接。

### WorkBuddy 上传技能包

如果已拿到 `archive-desk-skill-1.1.0.zip`，直接从第 2 步开始。已通过本地目录加载成功的用户无需重复上传。

1. 如果手上只有仓库，先按[下载说明](#安装通用-skill)获取源码，再运行以下命令生成独立技能包。不要直接上传整个仓库 ZIP。

   ```sh
   (cd "$HOME/archive-library/plugins/archive-desk/skills/archive-desk" && zip -q "$HOME/Downloads/archive-desk-skill-1.1.0.zip" SKILL.md scripts/desk.py scripts/sources.py scripts/mcp_server.py)
   ```

2. 在 WorkBuddy 中打开「专家·技能·连接器」→「技能」→「添加技能」→「上传技能」，选择技能 ZIP。可参考 [WorkBuddy 技能说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)。
3. 在「已安装」中确认 `archive-desk` 已启用，新建对话并发送「使用 archive-desk 查看知识库状态」。

## 首次初始化

在装好插件或 Skill 的客户端里发送：

> 使用 archive-desk 初始化本机知识库。已有知识库就直接使用，告诉我当前目录和同步方式。

按提示确认名称、绝对目录和同步方式。开启后台后每天本地时间 00:00 同步，关闭后台则在普通搜索前同步。安装第二个客户端时直接查询即可。

**仅使用 MCP 或命令行**的用户先按[下载说明](#安装通用-skill)取得源码，无需建立任何技能链接。在终端执行：

```sh
python3 "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/desk.py" status
```

仅当返回 `setup_required: true` 时执行下面的初始化命令。已有配置时再次执行会改变当前知识库。

```sh
python3 "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/desk.py" setup --name "归档知识库" --directory "$HOME/ArchiveDeskData"
```

命令行初始化不会自动开启后台。需要定时同步时执行：

```sh
python3 "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/desk.py" watch
```

### 验证安装

1. 发送「用 archive-desk 查看最近 3 条归档，只列来源和标题」。新库显示 0 条也可能是正常的。
2. 在 Claude Code、WorkBuddy 或 DSH 中发送「用 archive-desk 归档这个会话」。如果有多个候选，核对项目和会话 ID。Codex 用户可通过客户端归档一个会话，再开新对话手动同步。
3. 在另一个已接入的客户端里发送「用 archive-desk 搜索所有来源中包含‘归档这个会话’的记录」。核对返回的来源和项目。也可用下方[示例 JSONL](#导入-jsonl)验证，无需分享真实对话。

首次同步返回的 `indexed` 表示入库会话数，`sources` 为来源分布，`pending` 列出缺失或可能过期的记录。接入客户端只提供调用入口，是否收录其历史会话由下表决定。

## 统一归档

所有客户端使用同一 macOS 账号下的配置和数据库。首次在任意一处初始化即可。升级 1.0.x 前先停止旧版后台任务，更新全部客户端后再运行新版 `watch`。旧版同步只认识 Codex，会清掉其他来源的索引。请勿新旧混用。

| 来源 | 入库方式 | 读取位置（相对用户主目录） |
| --- | --- | --- |
| Codex | 已归档的主会话 | `.codex/archived_sessions`、`state_5.sqlite` |
| Cursor | 工作区明确标记归档，或手动选择 | `.cursor/projects/*/agent-transcripts`、`Library/Application Support/Cursor/User` 中的工作区和全局 state.vscdb |
| Claude Code | 手动选择 | `.claude/projects/*/*.jsonl` |
| WorkBuddy | 手动选择 | `.workbuddy-ai/projects/*/*.jsonl` |
| DeepSeek DSH | 手动选择，排除 delegationDepth 非零的子会话 | `.dsh/sessions/*/*/session.*.jsonl.zstd` |
| OpenCode | 主会话有 time_archived 或手动选择 | `.local/share/opencode/opencode.db` |
| 其他工具 | 手动放入导出文件 | 知识库下的 `inbox/<来源>/<会话ID>.jsonl` |

在仓库根目录也可以直接运行：

```sh
desk=plugins/archive-desk/skills/archive-desk/scripts/desk.py
python3 "$desk" sessions --source claude --limit 10
# 把示例 ID 换成上一步返回的完整 id
python3 "$desk" archive --id "claude:example"
python3 "$desk" search 分页
python3 "$desk" search 分页 --source claude
python3 "$desk" unarchive --id "claude:example"
```

手动选择将持续跟踪该会话的新消息，直到取消。取消只影响本库，原生已归档会话仍会同步。来源缺失时保留上次快照并报告 pending。只有标题、缺少正文或采用未知格式的候选可能无法导入。时间缺失的消息可全文搜索，不参与日期筛选。数据库记录的 line 是序号，JSONL 的 line 是解压后行号。Cursor 无归档时间时使用首次检测时间。

## 导入 JSONL

先完成[首次初始化](#首次初始化)。例如在知识库内创建 `inbox/mytool/meeting.jsonl`，内容为 UTF-8，每行一条消息：

```json
{"role":"user","content":"分页如何实现？","timestamp":"2026-04-20T10:00:00+08:00","project":"demo"}
{"role":"assistant","content":"查询参数使用 page 和 size。","timestamp":"2026-04-20T10:01:00+08:00","project":"demo"}
```

来源使用小写英文字母开头，可含数字、下划线和短横线，不能与内置来源重名。在仓库根目录执行下方命令，应查到 `mytool:meeting`。

```sh
desk=plugins/archive-desk/skills/archive-desk/scripts/desk.py
python3 "$desk" sync
python3 "$desk" search 分页 --source mytool
```

文件修改时间作为归档时间。移走该文件并保留 inbox 目录，下次同步会移除对应索引。请保留原始备份。

## 配置只读 MCP

先完成[首次初始化](#首次初始化)。如果客户端支持本地 stdio MCP，请在终端运行以下命令，得到 Python 和服务脚本的绝对路径。

```sh
python3 -c 'import sys; print(sys.executable)'
echo "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/mcp_server.py"
```

对于使用 `mcpServers` 配置的客户端，将下方 `command` 和 `args` 中的路径分别替换为上面两行输出。已有其他服务时，只合并 `archive-desk` 这一项。采用表单配置的客户端选择 stdio，命令填 Python 路径，参数填脚本路径。

仅向信任的客户端开放，授权后它可以检索所有已收录来源。服务只提供 `archive_search`，读取最新已同步快照，不接受任意文件路径。可传 words、source、project、id、start、end、limit（最多 20）。

```json
{
  "mcpServers": {
    "archive-desk": {
      "command": "/absolute/path/to/python3",
      "args": ["/absolute/path/archive-library/plugins/archive-desk/skills/archive-desk/scripts/mcp_server.py"]
    }
  }
}
```

保存并重启客户端，确认工具列表出现 `archive_search`，再发送「用 archive_search 列出最近三条归档」。MCP 不负责刷新。未开启后台时，在终端手动执行下方命令更新索引。

```sh
python3 "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/desk.py" sync
```

## 查询示例

| 你可以问 | 查询范围 |
| --- | --- |
| 最近归档了什么？ | 按归档时间查看 |
| 上个月 demo 项目的搜索功能是怎么改的？ | 按项目和本地消息日期筛选 |
| 继续看这个会话里的补丁和测试结果 | 在同一会话中定位原始行号 |

多个关键词可以分别出现在同一会话的不同消息中。索引排除子任务、进度消息和大部分工具输出，无法还原每次文件改动。

## 同步与隐私

- 开启后台后，每天按 Mac 本地时间 00:00 同步一次。睡眠期间错过的任务会在唤醒后补跑。普通查询只读取已有索引，需要立即刷新时执行 `sync`。关闭后台后恢复查询前同步。
- Codex 适配器只读访问 `$CODEX_HOME/state_5.sqlite` 和 `archived_sessions/`，默认根目录为 `~/.codex`。依赖 Codex 内部数据格式，版本变化可能影响兼容性。
- 索引文件 `archive-desk.sqlite3` **以明文保存**问答、项目路径、分支和可识别的补丁。脚本不联网，但查询片段会进入当前 AI 客户端对话，受所用服务的数据设置约束。请勿共享索引、原始会话或包含敏感内容的查询结果。
- 取消归档后，下次同步会从索引移除该会话。更换目录会重建索引并保留旧库。手动选择和 inbox 归属原库，迁移前请停用后台并完整备份库目录。可在插件中请求「更换知识库目录」，后台模式下需重新启用同步。

## 更新与卸载

多个客户端共用同一库。只卸载其中一个时，保留其他客户端仍在用的源码、后台和索引。

- **符号链接安装**：更新前关闭后台，在仓库目录执行 `git pull --ff-only`，再重启客户端并按需重新开启后台。卸载时在上方对应的 skills 目录中移除 `archive-desk` 链接即可。用 ZIP 下载源码的用户可将新版解压到相同路径，先备份自行改动的文件。
- **上传技能包**：在客户端的技能管理页面卸载旧包，再上传新版。若由它管理后台同步，先停止后台，更新后重新开启。
- **MCP**：移除配置中的 `archive-desk` 服务并重启客户端。若不再使用其他入口，删除源码前先运行 `python3 "$HOME/archive-library/plugins/archive-desk/skills/archive-desk/scripts/desk.py" stop`。
- **Codex 插件**：按下方步骤更新或卸载。

通过 GitHub 安装的用户可刷新市场并重新安装插件。更新前先让插件「关闭后台同步」，更新后重启 Codex，按需重新开启，以更新后台脚本副本。

```sh
codex plugin marketplace upgrade archive-library
codex plugin add archive-desk@archive-library
```

若这是最后一个客户端，先关闭后台同步。卸载 Codex 插件时执行：

```sh
codex plugin remove archive-desk@archive-library
codex plugin marketplace remove archive-library
```

卸载会保留索引和配置。若要彻底清理，先确认后台已停止，再手动移除自选目录下的 `archive-desk.sqlite3` 和 `~/Library/Application Support/ArchiveDesk`。请保留其他文档和 Codex 原始归档。

## 本地开发与排查

在仓库根目录执行以下命令。未初始化时 `status` 返回预设值。

```sh
desk=plugins/archive-desk/skills/archive-desk/scripts/desk.py
python3 "$desk" status
python3 "$desk" search 搜索 分页 --project demo
python3 "$desk" search --recent --limit 5 --excerpts 0
```

已有知识库时跳过 `setup`，避免变更当前配置。用 `sync` 手动刷新，`watch` 启用后台，`stop` 停止后台。

- 找不到插件时，执行 `codex plugin marketplace list` 检查来源。已使用本地同名市场的用户可继续使用本地源。
- 压缩归档报错时检查 `zstd --version`。若后台失败，检查 `~/Library/Application Support/ArchiveDesk/sync.err` 和目录权限。
- 用 `launchctl print gui/$(id -u)/local.archive-desk.sync` 检查最近退出码。定时任务空闲时显示未运行是正常的。

[版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)
