"use client";
import { Search, Files } from "lucide-react";
import { PersonalFolders } from "@/components/personal-folders";
import { useState } from "react";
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
  const [folder, selectFolder] = useState("");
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
    queryKey: ["personal", folder, q, skip, limit],
    queryFn: ({ signal }) =>
      read(
        "personal",
        { folder, q, skip: String(skip), limit: String(limit) },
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
  /** @function 切换文件夹时清空上一个目录的搜索条件并回到首页
   * @param id 目标文件夹 ID，空串表示根目录
   */
  function changeFolder(id: string) {
    selectFolder(id);
    offset(0);
    search("");
  }
  return (
    <>
      <PersonalFolders
        value={folder}
        disabled={!!editor || job.isPending}
        select={changeFolder}
        search={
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
        }
      />
      <p className="text-xs text-muted">
        文件夹用于归类，编辑后新旧版本都保留在当前文件夹。
      </p>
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
          {q ? "没有匹配的文件" : "暂无文件"}
        </p>
      )}
      {files.data?.rows.map((r) => (
        <section key={r.id} className="hub-card">
          <b>{r.title}</b>
          <p>
            {r.project} · {r.archived} · {r.reviewed ? "已分析" : "待清理分析"}{" "}
            · {r.extracted ? "已提炼" : "待提炼"}
          </p>
          <div className="hub-row">
            <Source id={r.id} />
            <button
              className="act"
              onClick={() => {
                fail("");
                void download("original", false, { ...r, alias: null }).catch(
                  (e) => fail(e.message)
                );
              }}
            >
              下载原件
            </button>
            {r.editable && (
              <button
                className="act"
                disabled={!!editor || job.isPending}
                onClick={() => openText(r)}
              >
                编辑
              </button>
            )}
            {(!r.reviewed || !r.extracted) && (
              <OrganizeAI documents={[{ id: r.id, signature: r.signature }]} />
            )}
          </div>
        </section>
      ))}
      <Pagination
        total={files.data?.total || 0}
        skip={skip}
        size={limit}
        change={(n, l) => {
          offset(n);
          size(l);
        }}
      />
    </>
  );
}
/** *********************************** E 资料管理 **************************************** */
