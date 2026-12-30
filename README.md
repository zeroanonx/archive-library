<p align="center"><img src="plugins/archive-desk/assets/archive.svg" width="100" alt="archive-desk"></p>
<h1 align="center">archive-desk</h1>
<p align="center">在 Codex 里查找归档对话，追溯需求、修改日期和代码片段。</p>
<p align="center">macOS · Python 3.9+ · SQLite · MIT</p>

还记得做过某个功能，却忘了在哪个项目？在 Codex 中选择 `@archive-desk`，试着问：

> 上次处理搜索分页时，改了哪些文件？当时怎么验证的？

插件按会话查找关键词，返回项目路径、消息时间和原始记录行号。补丁只说明尝试过修改。要确认是否提交或上线，仍需查 Git 或发布记录。

## 安装

需要 macOS、支持 `codex plugin` 的 Codex CLI、Python 3.9 或更高版本，以及至少一条已归档的本机会话。压缩归档需要 `zstd`，可用 `brew install zstd` 安装。

```sh
codex plugin marketplace add zeroanonx/archive-library
codex plugin add archive-desk@archive-library
```

重新打开 Codex，在新对话中选择插件并发送「初始化」。确认知识库名称、绝对目录和同步方式。建议使用私人、未同步到云端的目录，放在 Codex 数据目录之外。

首次导入后，检查 `indexed`（已索引）、`archived`（已归档主会话）和 `pending`（缺失或可能过期的记录）。如果没有归档，先归档一个会话再同步。

## 查询示例

| 你可以问 | 查询范围 |
| --- | --- |
| 最近归档了什么？ | 按归档时间查看 |
| 上个月 demo 项目的搜索功能是怎么改的？ | 按项目和本地消息日期筛选 |
| 继续看这个会话里的补丁和测试结果 | 在同一会话中定位原始行号 |

多个关键词可以分别出现在同一会话的不同消息中。索引排除子任务、进度消息和大部分工具输出，无法还原每次文件改动。

## 同步与隐私

- 每次查询前都会同步。可选的后台模式在登录时启动，监听归档目录变化，并每 300 秒运行一次。发送「关闭后台同步」即可切回按需同步。
- 脚本只读访问 `$CODEX_HOME/state_5.sqlite` 和 `archived_sessions/`，默认根目录为 `~/.codex`。依赖 Codex 内部数据格式，版本变化可能影响兼容性。
- 索引文件 `archive-desk.sqlite3` **以明文保存**问答、项目路径、分支和可识别的补丁。脚本不联网，但查询片段会进入当前 Codex 对话，受所用服务的数据设置约束。请勿共享索引、原始会话或包含敏感内容的查询结果。
- 取消归档后，下次同步会从索引移除该会话。更换目录会重建索引并保留旧库。可在插件中请求「更换知识库目录」，后台模式下需重新启用同步。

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
python3 "$desk" setup --name "开发档案" --directory "$HOME/ArchiveDeskData"
python3 "$desk" search 搜索 分页 --project demo
python3 "$desk" search --recent --limit 5 --excerpts 0
```

已有知识库时跳过 `setup`，避免变更当前配置。用 `sync` 手动刷新，`watch` 启用后台，`stop` 停止后台。

- 找不到插件时，执行 `codex plugin marketplace list` 检查来源。已使用本地同名市场的用户可继续使用本地源。
- 压缩归档报错时检查 `zstd --version`。若后台失败，检查 `~/Library/Application Support/ArchiveDesk/sync.err` 和目录权限。
- 用 `launchctl print gui/$(id -u)/local.archive-desk.sync` 检查最近退出码。定时任务空闲时显示未运行是正常的。

[版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)
