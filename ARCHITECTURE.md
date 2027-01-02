# Archive Desk 开发导航

源码按前端和后端独立维护。插件目录保留插件清单、品牌图标、技能说明和任务模板。可执行入口只在 backend/bin 维护。修改程序时只编辑源码，离线包由构建脚本生成。

## 源码与发布包映射

| 源码位置 | 发布包中相对于主技能的路径 |
| --- | --- |
| backend/bin/ | scripts/ |
| backend/src/archive_desk/ | scripts/archive_desk/ |
| frontend/app/assets/clients/ | assets/clients/，含许可和来源说明 |
| frontend/out/ | web/out/ |
| plugins/archive-desk/skills/archive-desk/references/ | references/ |

插件自身的 Logo 由插件清单引用。网页在构建时内嵌 frontend/app/assets 下的图标，从 frontend/package.json 读取版本。发布时校验前端和两份插件清单版本一致。

本地打包、Git 升级缓存和源码压缩包更新共用 backend/src/archive_desk/infrastructure/bundle.py。组装时只向临时目录写入文件，将两份 MCP 清单的源码路径转换为包内路径。源码模式运行 backend/bin/archive-desk，发布模式运行主技能 scripts/archive-desk。两者使用相同的子命令。

## 从功能找到文件

| 需求 | 前端入口（frontend/app） | 后端入口（backend/src/archive_desk） |
| --- | --- | --- |
| 会话列表、搜索和正文 | view/home/ | services/library.py、services/collection.py |
| 图片预览、导出 | view/home/components/preview.tsx、api/modules/archive.ts | services/pictures.py、services/maintenance.py |
| 客户端、收录、回收站 | components/management/ | services/manage.py、integrations/ |
| 知识中心和智能清理 | view/knowledge/、view/cleanup/、components/host-task.tsx | services/host_tasks.py、services/review_queue.py、services/insights.py |
| AI 任务中心与进度 | view/jobs/、components/task-actions.tsx、components/ui/task-progress.tsx | services/ai_queue.py、services/host_tasks.py、services/cleanup_batches.py |
| 上传、个人库和原件 | view/upload/、view/personal/、components/document-original.tsx | services/uploads.py、services/documents.py、services/retrieval.py |
| 健康检查、同步和备份 | view/diagnostics/、view/storage/ | services/maintenance.py、core/desk.py |
| MCP 工具声明和执行 | 宿主通过 stdio 调用 | mcp/schemas.py、mcp/mcp_tools.py、mcp/mcp_server.py |
| 命令和系统集成 | 无网页依赖的命令可直接运行 | cli/launcher.py、cli/commands.py、infrastructure/ |

## 任务中心

- 网页从 `/ai-queue`、`/jobs` 和 `/cleanup-history` 读取领取状态、业务计数与清理批次，按票据指纹合并。顶部入口使用 `/ai-count`。领取队列串行执行，普通任务、上传请求和清理批次分别保存回执。
- 网页通过 `POST /manage` 发送 `claim_tasks`、`queue_handoff`、`release_handoff` 或 `cancel_tasks`，使用确认时的指纹列表。取消在同步锁内核对当前票据，撤销对应写入权限后再通知本机执行进程停止。外部宿主进程由其客户端管理。
- 外部交接使用 `queue_handoffs` 保存领取码与票据的指纹、顺序、权限、有效期和领取状态。完整 MCP 的 `archive_next_task(queue=...)` 在同步锁内核对范围和上一项的回执。无参数调用不领取已交接批次。
- 本机执行使用独立临时会话，只开放当前任务所需的 MCP 工具。执行报告保存在本次服务内存中，最多 50 份。上传暂存区与正式索引分开，确认保存位置后才发布原件与提炼结果。

## 前端约定

以 [next-app-template](https://github.com/zeroanonx/next-app-template/tree/e0c39d2eb4b35514a3f506df4d158d2174087948) 的 app 目录为基础。路径别名 `@/*` 指向 `frontend/app/*`。

- 页面实现统一放在 `app/view/<页面名>/index.tsx`。路由的 `page.tsx` 只导出对应的页面。首页用 home，工作区沿用 knowledge、cleanup、diagnostics、storage、projects，缺页提示用 not-found。新增工作区页面时同步更新布局导航、服务端静态白名单和打包校验。
- `app/layout.tsx` 和 `app/providers.tsx` 管理全局布局和上下文。工作区布局在 `app/layout/workspace.tsx`，页面私有组件放在对应的 view 子目录，跨页组件放在 `app/components/`，基础控件放在 `app/components/ui/`。
- api、type、hooks、stores、constants、lib 和 utils 目录按 modules 拆分，通过 index.ts 统一导出。请求由 `api/modules/archive.ts` 管理，接口响应类型在 `type/modules/responses.ts`。lib 存放通用工具，utils 存放归档展示逻辑。
- 样式位于 `app/assets/styles/`，客户端图标和许可证位于 `app/assets/clients/`。生产环境继续使用静态导出，由本机 Python 服务提供网页和受保护的接口。

## 后端约定

- `api/viewer.py` 限制本机 HTTP 访问，验证 Host、凭证及写入来源。GET 查询通过 `services/library.py` 等服务读取，POST /manage 由 `services/manage.py` 分派操作，保留写锁、版本校验与失败明细。
- `mcp/` 处理 stdio、工具模式、参数校验与确认。默认只读模式只暴露 archive_search。完整模式使用 --full。MCP 和 HTTP 复用服务层，互不调用各自的传输入口。
- `core/desk.py` 维护归档同步、检索与计划任务协调。`db/schema.py` 初始化基础表，专题索引由对应服务维护。`integrations/` 对接各客户端文件和数据库，`infrastructure/` 处理平台锁、计划任务包与升级。业务模块不能导入 HTTP、MCP 或 CLI 入口。
- `paths.py` 区分源码和离线包。定时任务继续调用 sync.py，文件内容为可独立运行的 Python ZIP，由 worker.py 原子替换。用户库、凭证和日志不进入发布包。

## 构建和验收

从仓库根目录运行，Windows 按本机安装将 python3 换成 python。日常使用仍通过 archive-desk 命令。

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend typecheck
pnpm --dir frontend lint
pnpm --dir frontend build
python3 -B -m unittest discover -s backend/tests
python3 -B backend/scripts/package_plugin.py
```

archive_search 的 question、words 和原文读取均可通过 area 限定 sessions、public 或 personal，folder 仅用于 personal 的一级文件夹精确匹配，分页前与分类条件取交集。省略 area 时沿用全库检索。个人库接口 /personal 传 directory 且省略 folder 时按逻辑文件夹和项目路径逐层分页，空串代表顶层，搜索限定当前子树。create_folder 接受可选 parent 路径，完整路径保存在 personal_folders.name，上传仍按 ID 关联。

源码直接读取 frontend/out 和 backend/src。发布脚本把网页和 Python 包分别写进主技能的 web/out 和 scripts/archive_desk，连同 9 个技能、任务模板和插件清单生成 macOS 的 dist/archive-desk.zip 和 Windows 的 dist/archive-desk-windows.zip。解压后可独立使用。复制插件到宿主缓存时使用解压后的插件目录，单独复制源码中的 plugins 目录会缺少运行文件。
