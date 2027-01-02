<p align="center"><img src="plugins/archive-desk/assets/archive.svg" width="72" alt=""></p>
<h1 align="center">Archive Desk</h1>
<p align="center">把分散在不同 AI 客户端的对话和项目资料放进本地知识库，随时找回原话、文件和决策依据。</p>
<p align="center">
  <a href="https://github.com/zeroanonx/archive-library/releases/latest/download/archive-desk.zip">下载 macOS 版</a> ·
  <a href="https://github.com/zeroanonx/archive-library/releases/latest/download/archive-desk-windows.zip">下载 Windows 版</a> ·
  <a href="plugins/archive-desk/docs/guide.md">使用手册</a> ·
  <a href="CHANGELOG.md">更新日志</a>
</p>

![Archive Desk 会话阅读页，左侧选择项目，中间浏览会话，右侧核对原文](plugins/archive-desk/docs/home.png)

## 让 AI 安装

把下面这段话发给能在你电脑上执行命令的 AI。已有安装包时，附上文件路径即可。

```text
请按 https://github.com/zeroanonx/archive-library 的 INSTALL.md 安装 Archive Desk。
优先使用我提供的安装包，安装本地网页、archive-desk 命令和 9 个 Skill，为当前 AI 客户端配置完整 MCP。
复用已有知识库。首次建库时，先让我确认保存位置和要接入的客户端。开启自动收录或定时同步前先问我。
安装后打开网页，核对知识库位置、会话数量和 MCP 连接，不展示会话正文。
```

只想在浏览器里查资料？把第二行换成「只安装本地网页和命令，跳过 Skill 和 MCP」。安装后随时运行 `archive-desk open` 打开网页。

> 首次接入会收录所选客户端的全部可读历史，包括未归档会话。知识库以明文保存在本机，请选用私人目录。使用云端 AI 时，相关内容可能发送给模型服务并产生费用。

## 最佳实践：从收录到问答

第一次使用，建议先接入一个常用客户端，用一条熟悉的会话走完这五步。

```mermaid
flowchart LR
    A["① 客户端管理<br/>接入并收录会话"] --> B["② 同步管理<br/>开启每日同步"]
    B --> C["③ 智能清理<br/>核对清理建议"]
    C --> D["④ 知识中心<br/>提炼摘要与要点"]
    D --> E["⑤ 开始问答<br/>回到原文核实"]
```

| 步骤 | 操作 | 如何确认 |
| --- | --- | --- |
| 1. 收录会话 | 在「客户端管理」勾选来源，点「保存接入范围」。后续可在「选择收录」补录会话。 | 在「全部会话」搜一句原话，核对来源和时间。 |
| 2. 开启同步 | 在「同步管理」开启「每日自动同步」，选时间并保存计划。需要收录新会话时，为支持的客户端单独开启「自动收录」。 | 计划显示「已加载」和预定时间。 |
| 3. 智能清理 | 先做增量分析，查看「待复核」和「建议清理」。不确定的内容先保留。 | 对照原文核实建议，已执行的操作可在「批次记录」查看。 |
| 4. 知识提炼 | 在「知识中心」提交知识提炼任务。若尚无索引，先在「索引与提炼设置」点「更新索引」。 | 打开一条提炼结果，检查摘要、分类和要点引用的原文。 |
| 5. 开始问答 | 在已接入的 AI 客户端输入 `$archive-ask`，写明项目和问题。 | 根据回答里的会话或文件名、证据位置核对结论。 |

**第 3、4 步提交的任务都需要领取。** 提交后打开 [AI 领取任务](#把任务交给-ai)，先完成清理复核，再提炼保留的内容。网页定时同步只更新本地资料，不会自动调用模型。详见[首次整理与日常维护](plugins/archive-desk/docs/guide.md#首次整理与日常维护)。

## 从资料到答案

在 Codex 输入 `$archive-ask` 后直接写问题。默认搜索历史会话、知识库和个人库，每项结论附原文出处。也可限定范围，例如 `$archive-ask 只查个人库「项目资料」文件夹，最新的验收标准是什么？`。详见[提问与出处](plugins/archive-desk/docs/guide.md#直接提问)。

<details>
<summary>查看会话与上传资料的检索路径</summary>

```mermaid
flowchart LR
    A[AI 客户端] -->|接入并同步| B[(本地知识库)]
    C[文件或文件夹] --> D[暂存与预览]
    D -->|选择保存位置| B
    B --> E[全局检索]
    B --> F[向 AI 提问]
    E --> G[核对会话原文或文件原件]
    F --> G
```

</details>

比如，你记得团队讨论过离线地图，却忘了为什么按城市下载。打开 **知识中心 → 全局检索**，搜索「离线地图」，点「查看原文」就能回到当时的讨论。在已接入 Archive Desk 的 AI 客户端里，也可以这样问。

> $archive-ask 星图旅行为什么按城市下载离线地图？请列出当时的理由、跨城市行程的处理方案，并附上原始会话和证据行号。

<details>
<summary>查看全局检索截图</summary>

![全局检索中按关键词“地图”查找跨项目会话，匹配片段高亮显示](plugins/archive-desk/docs/explore.png)

</details>

## 把任务交给 AI

在上传、知识提炼或智能清理页面点 **提交任务**，再从顶部 **AI 领取任务** 打开队列。

| 执行方式 | 操作 |
| --- | --- |
| 本机 Codex | 勾选任务，点「本机领取」。需已安装并登录 Codex CLI。 |
| 其他 AI 客户端 | 点「复制外部 AI 指令」，发给已连接完整 MCP 的 AI。它会逐项领取，核实回执后继续。 |

复制前请核对数量。勾选后只交接所选项，未勾选时包含当前筛选下所有可交接项，**包括其他分页**。

![AI 任务中心的状态筛选、复制外部 AI 指令按钮和执行进度](plugins/archive-desk/docs/jobs.png)

<details>
<summary>上传资料 · 如何保留目录和原件？</summary>

拖入文件夹时可选择保留相对目录或平铺。文件先暂存，可直接保存，也可先让 AI 清理和提炼。处理后选择保存位置，把原件和结果一起存入知识库或个人库。

![上传页按文件夹展示暂存文件和关联任务数量](plugins/archive-desk/docs/upload.png)

</details>

<details>
<summary>智能清理 · AI 会直接删除会话吗？</summary>

分析只生成建议。待复核项可以汇总后一次确认，也可以明确委托 AI 执行。整条清理移入回收站，局部清理只隐藏阅读版段落。永久删除本机来源需要单独预检和确认，操作前请备份。

![智能清理页展示全库分析进度、待复核和建议清理数量](plugins/archive-desk/docs/cleanup.png)

</details>

截图使用示例数据，界面对应当前源码。已发布功能见[版本记录](CHANGELOG.md)。

## 更多帮助

[安装与验收](INSTALL.md) · [接入客户端](plugins/archive-desk/docs/guide.md#客户端检测与接入) · [只读 MCP](plugins/archive-desk/docs/guide.md#配置只读-mcp) · [备份与迁移](plugins/archive-desk/docs/guide.md#增量导出与换机) · [常见问题](plugins/archive-desk/docs/guide.md#常见问题)

[开发指南](ARCHITECTURE.md) · [反馈问题](https://github.com/zeroanonx/archive-library/issues) · [MIT 许可证](LICENSE)
