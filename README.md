<p align="center"><img src="plugins/archive-desk/assets/archive.svg" width="100" alt="archive-desk"></p>
<h1 align="center">archive-desk</h1>
<p align="center">一个本地知识库，跨 AI 工具找回需求、修改记录和对话。</p>
<p align="center">macOS · Python 3.9+ · SQLite · MIT</p>

还记得做过某个功能，却忘了在哪个项目？在 Codex 中选择 `@archive-desk`，试着问：

> 上次处理搜索分页时，改了哪些文件？当时怎么验证的？

插件按会话查找关键词，返回项目路径、消息时间和原始记录行号。补丁只说明尝试过修改。要确认是否提交或上线，仍需查 Git 或发布记录。

## Codex 安装

需要 macOS、支持 `codex plugin` 的 Codex CLI 和 Python 3.9 或更高版本。独立 Skill 和 MCP 不依赖 Codex CLI。压缩归档需要 `zstd`，可用 `brew install zstd` 安装。

```sh
codex plugin marketplace add zeroanonx/archive-library
codex plugin add archive-desk@archive-library
```

重新打开 Codex，在新对话中选择插件并发送「初始化」。确认知识库名称、绝对目录和同步方式。建议使用私人、未同步到云端的目录，放在 Codex 数据目录之外。

首次导入后，检查 `indexed`（已索引）、`archived`（已归档会话，外部来源按已索引计）和 `pending`（缺失或可能过期的记录）。如果没有归档，先归档一个会话再同步。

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

安装通用技能时，将仓库的 `plugins/archive-desk/skills/archive-desk` 整个目录复制或链接到对应客户端的 skills 目录。常用目录有 `~/.cursor/skills`、`~/.claude/skills`、`~/.dsh/skills`、`~/.workbuddy-ai/skills` 和 `~/.config/opencode/skills`。如客户端只支持上传，请按其要求导入包含 SKILL.md 和 scripts 的技能包。重载技能后可说「归档这个会话」或「在所有工具中查找分页修改」。无法确定当前 ID 时需选择候选。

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

### 其他工具导出

例如在知识库内创建 `inbox/mytool/meeting.jsonl`，内容为 UTF-8，每行一条消息：

```json
{"role":"user","content":"分页如何实现？","timestamp":"2026-04-20T10:00:00+08:00","project":"demo"}
{"role":"assistant","content":"查询参数使用 page 和 size。","timestamp":"2026-04-20T10:01:00+08:00","project":"demo"}
```

来源使用小写英文字母开头，可含数字、下划线和短横线，不能与内置来源重名。运行 `sync`，再执行 `search --source mytool`。文件修改时间作为归档时间。移走该文件并保留 inbox 目录，下次同步会移除对应索引。请保留原始备份。

### 只读 MCP

支持本地 stdio MCP 的客户端可配置以下服务。路径替换为实际绝对路径。仅向信任的客户端开放，授权后它可以检索所有已收录来源。服务只提供 `archive_search`，读取最新已同步快照，不接受任意文件路径。可传 words、source、project、id、start、end、limit（最多 20）。

```json
{
  "mcpServers": {
    "archive-desk": {
      "command": "python3",
      "args": ["/absolute/path/archive-library/plugins/archive-desk/skills/archive-desk/scripts/mcp_server.py"]
    }
  }
}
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
- 索引文件 `archive-desk.sqlite3` **以明文保存**问答、项目路径、分支和可识别的补丁。脚本不联网，但查询片段会进入当前 Codex 对话，受所用服务的数据设置约束。请勿共享索引、原始会话或包含敏感内容的查询结果。
- 取消归档后，下次同步会从索引移除该会话。更换目录会重建索引并保留旧库。手动选择和 inbox 归属原库，迁移前请停用后台并完整备份库目录。可在插件中请求「更换知识库目录」，后台模式下需重新启用同步。

## 更新与卸载

通过 GitHub 安装的用户可刷新市场并重新安装插件。更新前先让插件「关闭后台同步」，更新后重启 Codex，按需重新开启，以更新后台脚本副本。

```sh
codex plugin marketplace upgrade archive-library
codex plugin add archive-desk@archive-library
```

卸载前同样先关闭后台同步，然后执行：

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
python3 "$desk" setup --name "归档知识库" --directory "$HOME/ArchiveDeskData"
python3 "$desk" search 搜索 分页 --project demo
python3 "$desk" search --recent --limit 5 --excerpts 0
```

已有知识库时跳过 `setup`，避免变更当前配置。用 `sync` 手动刷新，`watch` 启用后台，`stop` 停止后台。

- 找不到插件时，执行 `codex plugin marketplace list` 检查来源。已使用本地同名市场的用户可继续使用本地源。
- 压缩归档报错时检查 `zstd --version`。若后台失败，检查 `~/Library/Application Support/ArchiveDesk/sync.err` 和目录权限。
- 用 `launchctl print gui/$(id -u)/local.archive-desk.sync` 检查最近退出码。定时任务空闲时显示未运行是正常的。

[版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)
