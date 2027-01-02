"use client";
import { TaskActions } from "@/components/task-actions";
import { PublishUploads } from "@/components/publish-uploads";
import { PersonalFolders } from "@/components/personal-folders";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CloudUpload,
  FileText,
  FolderOpen,
  Search,
  Trash2,
  X,
  CircleCheck,
  CircleAlert,
} from "lucide-react";
import { manage, read } from "@/api";
import { useAction, useDashboard } from "@/hooks";
import type { Library, Responses } from "@/type";

type Incoming = { path: string; file?: File; error?: string };
type BatchRow = { path: string; error?: string };

/** *********************************** S 文件接收 **************************************** */
/** @function 在独立上传页管理文件、目录和 AI 处理范围
 * @return 文件拖放、批次结果、待处理清单与同步设置
 */
export default function Upload() {
  const dashboard = useDashboard().data;
  const folder = useAction();
  const library = useQuery({
    queryKey: ["library"],
    queryFn: ({ signal }) => read("library", {}, signal),
  });
  return (
    <>
      <Documents projects={library.data?.projects || []} />
      <Queue />
      {dashboard && (
        <details className="hub-card">
          <summary>
            资料目录同步 · {dashboard.documentFolder ? "已开启" : "已关闭"}
          </summary>
          <p>
            启用后，手动和定时同步都会读取当前知识库「待导入」目录内支持的文件，按子目录归属项目。原件暂存在本机，修改后产生新的待处理文件。AI
            整理需要单独发起。
          </p>
          <div className="hub-row">
            {" "}
            <button
              className="act"
              disabled={folder.isPending}
              onClick={() =>
                folder.mutate({
                  action: "document_folder",
                  enabled: !dashboard.documentFolder,
                })
              }
            >
              {dashboard.documentFolder ? "关闭目录同步" : "启用待导入目录"}
            </button>
            <button
              className="act"
              disabled={folder.isPending}
              onClick={() => folder.mutate({ action: "open-directory" })}
            >
              打开知识库目录
            </button>
          </div>{" "}
          {folder.error && <p role="alert">{folder.error.message}</p>}
        </details>
      )}

      <a href="/workspace/jobs" className="underline">
        前往任务中心导入飞书、语雀、钉钉资料
      </a>
    </>
  );
}
/** @function 在拖放事件结束前取得目录入口，逐页读取每层目录，保留相对路径
 * @param transfer 浏览器提供的拖放数据
 * @return 可上传文件及无法读取的路径
 */
async function droppedFiles(transfer: DataTransfer): Promise<Incoming[]> {
  const entries = Array.from(transfer.items)
    .filter((item) => item.kind === "file")
    .map((item) => ({
      entry: item.webkitGetAsEntry?.(),
      file: item.getAsFile(),
    }));
  const files: Incoming[] = [];
  if (!entries.length)
    return Array.from(transfer.files, (file) => ({
      file,
      path: file.webkitRelativePath || file.name,
    }));
  /** @function 读取单个目录项，局部读取失败时继续处理同批其他文件
   * @param entry 文件或目录句柄
   */
  async function collect(entry: FileSystemEntry) {
    const path = entry.fullPath.replace(/^\/+/, "");
    try {
      if (entry.isFile) {
        const file = await new Promise<File>((resolve, reject) =>
          (entry as FileSystemFileEntry).file(resolve, reject)
        );
        files.push({ file, path });
        return;
      }
      const reader = (entry as FileSystemDirectoryEntry).createReader();
      // 同一个 reader 可能分多次返回同级文件，空页才表示读完。
      while (true) {
        const page = await new Promise<FileSystemEntry[]>((resolve, reject) =>
          reader.readEntries(resolve, reject)
        );
        if (!page.length) break;
        for (const child of page) await collect(child);
      }
    } catch {
      files.push({ path, error: "无法读取，请检查文件权限" });
    }
  }
  for (const { entry, file } of entries) {
    if (entry) await collect(entry);
    else if (file)
      files.push({ file, path: file.webkitRelativePath || file.name });
    else files.push({ path: "拖入项目", error: "无法读取，请使用选择文件夹" });
  }
  return files;
}

/** @function 文件选择与拖放共用暂存流程，逐项显示当批结果
 * @param props 项目输入建议
 * @return 拖放区、项目设置与批次明细
 */
function Documents(props: { projects: Library["projects"] }) {
  const client = useQueryClient();
  const structure = useRef<HTMLDialogElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const folder = useRef<HTMLInputElement>(null);
  const project = useRef<HTMLInputElement>(null);
  const [dragging, drag] = useState(false);
  const [progress, showProgress] = useState("");
  const [results, setResults] = useState<BatchRow[]>([]);
  const job = useMutation({
    retry: false,
    mutationFn: async ({
      incoming,
      base,
    }: {
      incoming: Promise<Incoming[]>;
      base: string;
    }) => {
      setResults([]);
      showProgress("正在读取文件列表…");
      const items = await incoming;
      if (!items.length) throw Error("没有找到文件，请选择文件或非空文件夹");
      // 选择与拖放共用一次目录决策，用户取消时尚未读取正文或写入暂存库。
      let keep = true;
      if (items.some((item) => item.path.includes("/"))) {
        const modal = structure.current;
        if (!modal) return;
        showProgress("等待确认文件夹结构");
        const choice = await new Promise<string>((resolve) => {
          modal.returnValue = "";
          modal.addEventListener("close", () => resolve(modal.returnValue), {
            once: true,
          });
          modal.showModal();
        });
        if (!choice) return;
        keep = choice === "keep";
      }
      for (const [i, item] of items.entries()) {
        const { file, path } = item;
        showProgress(i + 1 + " / " + items.length + " · " + path);
        let error = item.error;
        if (file) {
          try {
            if (!file.size) throw Error("文件为空");
            if (file.size > 16 * 1024 * 1024) throw Error("超过 16 MiB");
            const content = await new Promise<string>((resolve, reject) => {
              const reader = new FileReader();
              reader.onload = () =>
                resolve(String(reader.result).split(",")[1]);
              reader.onerror = () => reject(Error("读取失败"));
              reader.readAsDataURL(file);
            });
            const subfolder = keep
              ? path.split("/").slice(0, -1).join("/")
              : "";
            await manage({
              action: "stage_document",
              content,
              name: file.name,
              project: [base, subfolder].filter(Boolean).join("/"),
            });
          } catch (reason) {
            error = reason instanceof Error ? reason.message : "上传失败";
          }
        }
        setResults((previous) => [...previous, { path, error }]);
      }
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["uploads"] }),
  });
  /** @function 选择完成后释放文件控件，允许同一路径修改后重新上传
   * @param input 文件或文件夹选择控件
   */
  function select(input: HTMLInputElement) {
    const incoming = Array.from(input.files || [], (file) => ({
      path: file.webkitRelativePath || file.name,
      file,
    }));
    input.value = "";
    if (incoming.length && !job.isPending)
      job.mutate({
        incoming: Promise.resolve(incoming),
        base: project.current?.value.trim() || "",
      });
  }
  const failed = results.filter((r) => r.error).length;
  return (
    <section className="space-y-3">
      <div className="hub-row">
        <dialog
          className="upload-preview"
          ref={structure}
          aria-label="是否保留文件夹结构"
        >
          <h2 className="pt-4">是否保留文件夹结构？</h2>
          <p>
            保留时将相对目录追加到归属项目，例如「资料/合同」。平铺时只保留填写的项目，同项目下内容相同的文件会去重。
          </p>
          <div className="hub-row">
            <button
              className="act primary"
              onClick={() => structure.current?.close("keep")}
            >
              保留文件夹结构
            </button>
            <button
              className="act"
              onClick={() => structure.current?.close("flat")}
            >
              平铺文件
            </button>
            <button className="act" onClick={() => structure.current?.close()}>
              取消上传
            </button>
          </div>
        </dialog>
        <label htmlFor="upload-project" className="font-medium">
          归属项目
        </label>
        <input
          ref={project}
          className="field min-w-0 flex-1 sm:max-w-72"
          id="upload-project"
          list="document-projects"
          placeholder="可选，文件夹上传时选择目录结构"
          disabled={job.isPending}
        />
        <datalist id="document-projects">
          {props.projects.map((p) => (
            <option key={p.path} value={p.path} />
          ))}
        </datalist>
        <span className="max-sm:basis-full sm:ml-auto text-xs text-muted">
          文件先暂存，处理后选择保存位置
        </span>
      </div>
      <input
        ref={files}
        type="file"
        hidden
        multiple
        aria-label="知识文件"
        onChange={(e) => select(e.currentTarget)}
      />
      <input
        ref={folder}
        type="file"
        hidden
        multiple
        {...{ webkitdirectory: "" }}
        aria-label="知识文件夹"
        onChange={(e) => select(e.currentTarget)}
      />
      <div
        className="upload-drop"
        data-dragging={dragging}
        aria-busy={job.isPending}
        onDragOver={(e) => {
          e.preventDefault();
          e.dataTransfer.dropEffect = job.isPending ? "none" : "copy";
          drag(!job.isPending);
        }}
        onDragLeave={(e) => {
          if (
            !(e.relatedTarget instanceof Node) ||
            !e.currentTarget.contains(e.relatedTarget)
          )
            drag(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          drag(false);
          if (!job.isPending)
            job.mutate({
              incoming: droppedFiles(e.dataTransfer),
              base: project.current?.value.trim() || "",
            });
        }}
      >
        <CloudUpload
          className="text-accent"
          size={32}
          strokeWidth={1.6}
          aria-hidden
        />
        <h2>拖拽文件或文件夹到此处</h2>
        <span className="text-muted text-xs">
          支持文本、Markdown、Office、PDF 和图片 · 单文件最多 16 MiB，正文最多 2
          MiB
        </span>
        <div className="hub-row mt-2 justify-center">
          <button
            className="act primary"
            disabled={job.isPending}
            onClick={() => files.current?.click()}
          >
            选择文件
          </button>
          <button
            className="act"
            disabled={job.isPending}
            onClick={() => folder.current?.click()}
          >
            <FolderOpen size={16} />
            选择文件夹
          </button>
        </div>
        {job.isPending && (
          <p role="status" className="max-w-full truncate">
            {progress}
          </p>
        )}
      </div>
      {job.error && <p role="alert">{job.error.message}</p>}
      {!!results.length && (
        <div className="rounded-xl border border-line overflow-hidden">
          <div className="hub-row px-4 py-2 bg-soft">
            <b>本批上传</b>
            <span role="status" className="text-muted">
              已暂存 {results.length - failed} · 失败 {failed}
            </span>
            {!job.isPending && (
              <button
                className="hub-action ml-auto"
                onClick={() => setResults([])}
              >
                清除记录
              </button>
            )}
          </div>
          <ul className="max-h-48 overflow-auto divide-y divide-line">
            {results.map(({ path, error }, i) => (
              <li key={i} className="flex items-center gap-2 px-4 py-2 text-xs">
                {error ? (
                  <CircleAlert size={15} className="text-critical shrink-0" />
                ) : (
                  <CircleCheck size={15} className="shrink-0 text-muted" />
                )}
                <span className="min-w-0 flex-1 truncate" title={path}>
                  {path}
                </span>
                <span
                  className={
                    error
                      ? "text-critical max-w-1/2 wrap-anywhere"
                      : "text-muted"
                  }
                >
                  {error || "已暂存"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
/** *********************************** E 文件接收 **************************************** */

/** *********************************** S 待处理区 **************************************** */
/** @function 查询暂存标题、正文和已提炼的内容，宿主工作时定期刷新
 * @return 未确认入库的文件和决策入口
 */
function Queue() {
  const [q, search] = useState("");
  const queue = useQuery({
    queryKey: ["uploads", q],
    queryFn: ({ signal }) => read("uploads", { q }, signal),
    refetchInterval: (query) =>
      query.state.data?.rows.some((r) => r.waiting) ? 3000 : false,
  });
  return (
    <section className="space-y-3">
      <div className="hub-row">
        <h2>
          待处理{" "}
          <span className="hub-pill">{queue.data?.rows.length ?? "…"}</span>
        </h2>
        <label className="list-search sm:ml-auto sm:max-w-72">
          <Search size={15} />
          <input
            type="search"
            placeholder="搜索文件、正文或提炼结果"
            aria-label="检索待处理文件"
            value={q}
            onChange={(e) => search(e.target.value)}
          />
        </label>
        {!q && queue.data?.rows.some((r) => !r.note && !r.waiting) && (
          <div className="hub-row">
            <b>批量清理和提炼</b>
            <TaskActions operation={{ action: "upload_batch" }} />
          </div>
        )}
        {!q && queue.data?.rows.some((r) => r.queueId) && (
          <div className="hub-row">
            <b>已有上传任务</b>
            <TaskActions
              operation={{
                action: "deliver_task",
                ids: queue.data.rows.flatMap((r) =>
                  r.queueId ? [r.queueId] : []
                ),
              }}
            />
          </div>
        )}
      </div>
      <PublishUploads rows={queue.data?.rows ?? []} />
      {queue.error && <p role="alert">{queue.error.message}</p>}
      {queue.isLoading && <p className="text-muted">正在读取暂存文件…</p>}
      {queue.data && !queue.data.rows.length && (
        <p className="hub-empty">{q ? "没有匹配的文件" : "暂无待处理文件"}</p>
      )}
      {!!queue.data?.rows.length && (
        <div className="overflow-hidden rounded-xl border border-line divide-y divide-line">
          <div className="upload-row hidden xl:grid bg-soft text-xs text-muted">
            <span>文件 / 项目</span>
            <span>状态</span>
            <span className="text-right">操作</span>
          </div>
          {queue.data?.rows.map((row) => (
            <Pending key={row.id + row.plan} row={row} q={q} />
          ))}
        </div>
      )}
      <p className="text-muted text-xs">
        原件保存在本机。交给宿主 AI 后，正文可能发送到模型服务。
      </p>
    </section>
  );
}
/** @function 按文件核对原文、提炼结果与整份清理方案
 * @param props 当前暂存版本和检索词
 * @return 任务创建、清理决策和保存去向
 */
function Pending(props: {
  row: Responses["uploads"]["rows"][number];
  q: string;
}) {
  const { row, q } = props;
  const job = useAction();
  const preview = useAction();
  const [accept, decide] = useState<boolean>();
  const [discard, confirmDiscard] = useState(false);
  const ref = { id: row.id, signature: row.signature };
  const hints = row.review?.paragraphs;
  const busy = job.isPending || row.waiting;
  const modal = useRef<HTMLDialogElement>(null);
  const destination = useRef<HTMLDialogElement>(null);
  const [folder, selectFolder] = useState("");
  const [choosing, choose] = useState(false);
  const needsDecision = !!hints?.length && accept === undefined;
  /** @function 打开详情，原文只在用户需要查看时读取
   * @param query 传入空字符串读取原文首页，省略时只看分析
   */
  function details(query?: string) {
    if (query !== undefined)
      preview.mutate({ action: "upload_preview", ...ref, q: query });
    else preview.reset();
    if (!modal.current?.open) modal.current?.showModal();
  }
  /** @function 确认个人库目录后连同清理决策一起入库，默认知识库保持原流程
   * @param area 用户选定的保存范围
   */
  function publish(area: "personal" | "public") {
    job.mutate(
      {
        action: "upload_publish",
        ...ref,
        area,
        folder: area === "personal" ? folder : undefined,
        accept,
        plan: row.plan,
      },
      { onSuccess: () => destination.current?.close() }
    );
  }
  const saveButtons = (
    <>
      <button
        className="hub-action"
        disabled={busy || needsDecision}
        onClick={() => publish("public")}
      >
        存入知识库
      </button>
      <button
        className="hub-action"
        disabled={busy || needsDecision}
        onClick={() => {
          job.reset();
          selectFolder("");
          choose(true);
          destination.current?.showModal();
        }}
      >
        存入个人库
      </button>
    </>
  );
  return (
    <div>
      <div className="upload-row grid hover:bg-soft">
        <button
          className="flex min-w-0 items-center gap-2 text-left hover:text-accent"
          title={row.title}
          onClick={() => details("")}
        >
          <FileText size={18} className="text-muted shrink-0" />
          <span className="min-w-0">
            <b className="block truncate font-medium">{row.title}</b>
            {row.project && (
              <span
                className="block truncate text-xs text-muted"
                title={row.project}
              >
                {row.project}
              </span>
            )}
          </span>
        </button>
        <span className="text-xs text-muted">
          {row.waiting
            ? "等待处理"
            : needsDecision
              ? "待确认"
              : row.note
                ? "已提炼"
                : "已暂存"}
        </span>
        <div className="hub-row xl:justify-end max-xl:col-span-2">
          <button className="hub-action" onClick={() => details("")}>
            预览
          </button>
          {row.note && !row.waiting ? (
            <button
              className="hub-action source-link"
              onClick={() => details()}
            >
              {needsDecision ? "核对方案" : "查看结果"}
            </button>
          ) : (
            <TaskActions
              disabled={job.isPending}
              operation={
                row.queueId
                  ? { action: "deliver_task", ids: [row.queueId] }
                  : { action: "upload_begin", ...ref }
              }
            />
          )}
          {!row.waiting && !needsDecision && saveButtons}
          <button
            className="hub-action hover:text-critical"
            disabled={job.isPending}
            aria-label={"放弃暂存 " + row.title}
            title="放弃暂存"
            onClick={() => confirmDiscard(true)}
          >
            <Trash2 size={15} />
          </button>
        </div>
      </div>
      {discard && (
        <div className="hub-row px-4 pb-2">
          <span>仅移除暂存副本，保留电脑原件。</span>
          <button
            className="act danger"
            disabled={job.isPending}
            onClick={() => job.mutate({ action: "upload_discard", ...ref })}
          >
            确认丢弃
          </button>
          <button className="act" onClick={() => confirmDiscard(false)}>
            取消
          </button>
        </div>
      )}
      {job.error && (
        <p className="px-4" role="alert">
          {job.error.message}
        </p>
      )}
      <dialog className="upload-preview" ref={modal} aria-label={row.title}>
        <div className="hub-row sticky top-0 bg-surface border-b border-line py-3">
          <b className="min-w-0 flex-1 truncate">{row.title}</b>
          <a data-task-center href="/workspace/jobs" className="act">
            AI 领取任务
          </a>
          <button
            className="hub-action"
            aria-label="关闭"
            onClick={() => modal.current?.close()}
          >
            <X size={18} />
          </button>
        </div>
        <div className="hub-row">
          <button
            className="act"
            disabled={preview.isPending}
            onClick={() => details("")}
          >
            预览原文
          </button>
          {q && (
            <button className="act" onClick={() => details(q)}>
              查看命中段落
            </button>
          )}
          {row.waiting ? (
            <button
              className="act"
              disabled={job.isPending}
              onClick={() => job.mutate({ action: "upload_cancel", ...ref })}
            >
              取消 AI 处理
            </button>
          ) : (
            <TaskActions
              disabled={busy}
              operation={{ action: "upload_begin", ...ref }}
            />
          )}
        </div>
        {preview.isPending && <p>读取中…</p>}
        {preview.data?.messages?.length === 0 && <p>正文没有匹配段落</p>}
        {preview.data?.messages?.map(([line, text]) => (
          <p className="whitespace-pre-wrap wrap-anywhere" key={line}>
            第 {line} 行 · {text}
          </p>
        ))}
        {preview.data?.next != null && (
          <button
            className="act"
            onClick={() =>
              preview.mutate({
                ...preview.variables!,
                skip: preview.data?.next ?? 0,
              })
            }
          >
            下一页原文
          </button>
        )}
        {row.note && (
          <>
            <p>
              {row.note.category} · {row.note.summary}
            </p>
            <p>{row.note.conclusion}</p>
            {row.note.facts.map((fact, i) => (
              <p key={i}>
                第 {fact.line} 行 · {fact.text}
              </p>
            ))}
          </>
        )}
        {row.review && (
          <p>
            AI 建议{row.review.decision} · {row.review.reason}
          </p>
        )}
        {!!hints?.length && (
          <>
            <p>原件始终保留，清理只作用于阅读版。</p>
            {hints.map((h) => (
              <p key={h.line + "-" + h.part}>
                第 {h.line} 行，第 {h.part} 段 · {h.reason}
                <span className="block whitespace-pre-wrap wrap-anywhere">
                  {h.text}
                </span>
              </p>
            ))}
            <div className="hub-row">
              {" "}
              <button
                className="act"
                aria-pressed={accept === true}
                onClick={() => decide(true)}
              >
                接受整份清理方案
              </button>
              <button
                className="act"
                aria-pressed={accept === false}
                onClick={() => decide(false)}
              >
                保留全部段落
              </button>
            </div>{" "}
            <p>
              {accept === undefined
                ? "请先决定是否应用方案"
                : accept
                  ? "已选择应用清理方案"
                  : "已选择保留全部段落"}
            </p>
          </>
        )}
        <div className="hub-row">{saveButtons}</div>
        {(preview.error || job.error) && (
          <p role="alert">{(preview.error || job.error)?.message}</p>
        )}
      </dialog>
      <dialog
        ref={destination}
        className="upload-preview"
        aria-label="选择个人库文件夹"
        onClose={() => choose(false)}
      >
        <h2 className="pt-4">选择个人库文件夹</h2>
        <p className="text-muted">{row.title}</p>
        {choosing && (
          <PersonalFolders
            value={folder}
            select={selectFolder}
            disabled={busy || needsDecision}
            cancel={() => destination.current?.close()}
            confirm={() => publish("personal")}
          />
        )}
        {job.error && <p role="alert">{job.error.message}</p>}
      </dialog>
    </div>
  );
}
/** *********************************** E 待处理区 **************************************** */
