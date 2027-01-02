"use client";
import { Popover } from "radix-ui";
import { DocumentOriginal } from "@/components/document-original";
import {
  Folder,
  FolderPlus,
  ChevronRight,
  Search,
  Files,
  FileImage,
  FileText,
  FileSpreadsheet,
  FileSliders,
} from "lucide-react";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { read, download } from "@/api";
import { useAction } from "@/hooks";
import { Source } from "@/components/workspace/controls";
import { Pagination } from "@/components/workspace/pagination";
import { OrganizeAI } from "@/components/organize-ai";
import type { Responses } from "@/type";

/** *********************************** S 资料管理 **************************************** */
/** @function 进入本机个人资料列表
 * @return 个人文件夹、搜索和文件编辑器
 */
export default function Personal() {
  const modal = useRef<HTMLDialogElement>(null);
  const create = useAction();
  const [directory, navigate] = useState("");
  const parts = directory ? directory.split("/") : [];
  const [q, search] = useState("");
  const [skip, offset] = useState(0);
  const [limit, size] = useState(20);
  const [editor, edit] = useState<{
    name: string;
    project: string;
    content: string;
    previous: { id: string; signature: string };
  }>();
  const job = useAction();
  const [error, fail] = useState("");
  const files = useQuery({
    queryKey: ["personal", directory, q, skip, limit],
    queryFn: ({ signal }) =>
      read(
        "personal",
        { directory, q, skip: String(skip), limit: String(limit) },
        signal
      ),
  });
  /** @function 编辑前按版本读取可编辑文件的完整文字
   * @param row 当前文件版本
   */
  function openText(row: Responses["personal"]["rows"][number]) {
    const previous = { id: row.id, signature: row.signature };
    job.mutate(
      { action: "edit_text", previous },
      {
        onSuccess: (r) =>
          edit({
            name: row.title || "",
            project: row.project || "",
            content: r.text || "",
            previous,
          }),
      }
    );
  }
  /** @function 切换目录时重新从第一条目录或文件开始浏览
   * @param path 从个人库开始的完整相对路径
   */
  function enter(path: string) {
    navigate(path);
    offset(0);
    search("");
  }
  return (
    <>
      <div className="personal-toolbar">
        <nav aria-label="目录路径" className="hub-row text-muted text-[13px]">
          {[directory ? "个人库" : "全部文件", ...parts].map((part, index) => (
            <span
              key={index}
              className="inline-flex min-w-0 items-center gap-2"
            >
              {index > 0 && <ChevronRight size={14} aria-hidden="true" />}
              {index === parts.length ? (
                <span
                  className="break-all text-ink font-medium"
                  aria-current="page"
                >
                  {part}
                </span>
              ) : (
                <button
                  type="button"
                  className="break-all hover:underline"
                  onClick={() => enter(parts.slice(0, index).join("/"))}
                >
                  {part}
                </button>
              )}
            </span>
          ))}
        </nav>
        <div className="hub-row">
          <label className="list-search">
            <Search size={15} />
            <input
              type="search"
              placeholder="搜索文件名或项目"
              aria-label="搜索文件名或项目"
              value={q}
              onChange={(e) => {
                search(e.target.value);
                offset(0);
              }}
            />
          </label>
          <button
            type="button"
            className="act"
            disabled={!!editor || job.isPending || create.isPending}
            onClick={() => modal.current?.showModal()}
          >
            <FolderPlus size={15} />
            新建文件夹
          </button>
        </div>
      </div>
      <dialog
        ref={modal}
        aria-label="新建文件夹"
        className="m-auto w-[min(24rem,92vw)] rounded-xl p-5 backdrop:bg-black/40"
        onCancel={(e) => {
          if (create.isPending) e.preventDefault();
        }}
        onClose={() => {
          create.reset();
          modal.current?.querySelector("form")?.reset();
        }}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const name = String(
              new FormData(e.currentTarget).get("name")
            ).trim();
            create.mutate(
              { action: "create_folder", parent: directory, name },
              {
                onSuccess: () => {
                  enter(directory);
                  modal.current?.close();
                },
              }
            );
          }}
        >
          <h2>新建文件夹</h2>
          <p className="text-xs text-muted">
            保存到 {["个人库", ...parts].join(" / ")}
          </p>
          <input
            required
            autoFocus
            maxLength={100}
            className="field w-full"
            name="name"
            placeholder="请输入文件夹名称"
            aria-label="文件夹名称"
            disabled={create.isPending}
          />
          {create.error && <p role="alert">{create.error.message}</p>}
          <fieldset className="hub-row justify-end" disabled={create.isPending}>
            <button
              type="button"
              className="act"
              onClick={() => modal.current?.close()}
            >
              取消
            </button>
            <button className="act primary">创建</button>
          </fieldset>
        </form>
      </dialog>
      {q.trim() && (
        <p className="text-xs text-muted">
          搜索范围包含当前文件夹下的所有子目录
        </p>
      )}
      {editor && (
        <form
          className="hub-card grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            const name = String(data.get("name")).trim();
            job.mutate(
              {
                action: "personal_write",
                name: name.includes(".") ? name : name + ".md",
                content: String(data.get("content")),
                project: String(data.get("project")).trim(),
                previous: editor.previous,
              },
              {
                onSuccess: () => {
                  edit(undefined);
                  offset(0);
                  search("");
                },
              }
            );
          }}
        >
          <input
            required
            className="field"
            aria-label="文件名"
            name="name"
            maxLength={255}
            placeholder="文件名，默认 Markdown"
            defaultValue={editor.name}
          />
          <input
            className="field"
            aria-label="项目"
            name="project"
            placeholder="项目（可选）"
            defaultValue={editor.project}
          />
          <textarea
            className="field w-full col-span-full"
            aria-label="文件正文"
            rows={14}
            name="content"
            required
            defaultValue={editor.content}
          />
          <div className="hub-row col-span-full justify-end">
            <button className="act primary" disabled={job.isPending}>
              保存为新版本
            </button>
            <button
              className="act"
              type="button"
              disabled={job.isPending}
              onClick={() => edit(undefined)}
            >
              取消
            </button>
          </div>
        </form>
      )}
      {(job.error || files.error || error) && (
        <p role="alert">
          {job.error?.message || files.error?.message || error}
        </p>
      )}
      {files.isLoading && <p>正在读取文件</p>}
      {files.data && !files.data.total && (
        <p className="hub-empty">
          <Files size={26} aria-hidden="true" />
          {q ? "没有匹配的文件" : "此文件夹为空"}
        </p>
      )}
      {files.data && !!files.data.total && (
        <div className="personal-files">
          <table aria-label="个人库文件">
            <thead>
              <tr>
                <th scope="col">名称</th>
                <th scope="col">归属项目</th>
                <th scope="col">知识库状态</th>
                <th scope="col">归档时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {files.data.directories?.map(({ name, total }) => (
                <tr key={"dir:" + name}>
                  <td colSpan={5}>
                    <button
                      type="button"
                      className="file-name"
                      onClick={() => enter([...parts, name].join("/"))}
                    >
                      <Folder
                        size={21}
                        className="shrink-0 text-amber-500"
                        aria-hidden="true"
                      />
                      <span className="truncate" title={name}>
                        {name}
                      </span>
                      <span className="text-xs text-muted shrink-0">
                        {total} 个文件
                      </span>
                      <ChevronRight
                        size={15}
                        className="ml-auto shrink-0 text-muted"
                        aria-hidden="true"
                      />
                    </button>
                  </td>
                </tr>
              ))}

              {files.data.rows.map((r) => {
                const title = r.title || "未命名文件";
                const extension = title.split(".").pop()?.toLowerCase();
                const image = /^(png|jpe?g|webp|bmp)$/.test(extension || "");
                const sheet = /^(xlsx?|csv|tsv)$/.test(extension || "");
                const Icon = image
                  ? FileImage
                  : sheet
                    ? FileSpreadsheet
                    : extension === "pptx"
                      ? FileSliders
                      : FileText;
                return (
                  <tr key={r.id}>
                    <td title={title}>
                      <DocumentOriginal id={r.id}>
                        <Icon
                          size={21}
                          aria-hidden="true"
                          className={
                            image
                              ? "text-violet-500"
                              : sheet
                                ? "text-emerald-600"
                                : extension === "pdf"
                                  ? "text-red-500"
                                  : "text-blue-500"
                          }
                        />
                        <span className="truncate">{title}</span>
                      </DocumentOriginal>
                    </td>
                    <td
                      className="truncate text-muted"
                      title={r.project || undefined}
                    >
                      {r.project || "—"}
                    </td>
                    <td>
                      <span className="file-state" data-done={r.reviewed}>
                        {r.reviewed ? "已分析" : "待清理分析"}
                      </span>
                      <span className="file-state" data-done={r.extracted}>
                        {r.extracted ? "已提炼" : "待提炼"}
                      </span>
                    </td>
                    <td className="text-muted tabular-nums">
                      <time title={r.archived || undefined}>
                        {r.archived?.slice(0, 16).replace("T", " ") ||
                          "日期未知"}
                      </time>
                    </td>
                    <td>
                      <div className="file-actions">
                        <Source id={r.id} separatePreview />
                        <button
                          title="下载原件"
                          onClick={() => {
                            fail("");
                            void download("original", false, {
                              ...r,
                              alias: null,
                            }).catch((e) => fail(e.message));
                          }}
                        >
                          下载
                        </button>
                        {r.editable && (
                          <button
                            disabled={!!editor || job.isPending}
                            onClick={() => openText(r)}
                          >
                            编辑
                          </button>
                        )}
                        {(!r.reviewed || !r.extracted) && (
                          <Popover.Root>
                            <Popover.Trigger aria-label={"更多操作 · " + title}>
                              更多
                            </Popover.Trigger>
                            <Popover.Portal>
                              <Popover.Content
                                className="file-more"
                                align="end"
                                sideOffset={5}
                                collisionPadding={12}
                                aria-label={"整理 " + title}
                              >
                                <OrganizeAI
                                  documents={[
                                    { id: r.id, signature: r.signature },
                                  ]}
                                />
                              </Popover.Content>
                            </Popover.Portal>
                          </Popover.Root>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {files.data && files.data.total > limit && (
        <Pagination
          total={files.data.total}
          skip={skip}
          size={limit}
          change={(n, l) => {
            offset(n);
            size(l);
          }}
        />
      )}
    </>
  );
}
/** *********************************** E 资料管理 **************************************** */
