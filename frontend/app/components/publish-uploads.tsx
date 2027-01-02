"use client";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PersonalFolders } from "@/components/personal-folders";
import { manage } from "@/api";
import type { Responses } from "@/type";

type Upload = Responses["uploads"]["rows"][number];

/** @function 在上传页和任务中心确认已提炼文件的落点，打开时固定清单，防止轮询把新完成的文件带入本次保存
 * @param props 当前页面的暂存文件
 * @return 已完成数量、清理方案、保存位置与逐文件失败回执
 */
export function PublishUploads(props: { rows: Upload[] }) {
  const ready = props.rows.filter((r) => r.note && !r.waiting);
  const dialog = useRef<HTMLDialogElement>(null);
  const [snapshot, setSnapshot] = useState<Upload[]>([]);
  const [ids, select] = useState<string[]>([]);
  const [folder, setFolder] = useState("");
  const [area, setArea] = useState("");
  const [decision, decide] = useState("");
  const [progress, setProgress] = useState("");
  const client = useQueryClient();
  const chosen = snapshot.filter((r) => ids.includes(r.id));
  const hints = chosen.some((r) => r.review?.paragraphs?.length);
  const publish = useMutation({
    retry: false,
    mutationFn: async () => {
      const failed: string[] = [];
      // 沿用单文件入库事务，已成功的文件不参与下一次重试。
      for (const [index, row] of chosen.entries()) {
        setProgress("正在保存 " + (index + 1) + " / " + chosen.length);
        try {
          await manage({
            action: "upload_publish",
            id: row.id,
            signature: row.signature,
            plan: row.plan,
            accept: decision === "accept",
            area: area === "personal" ? "personal" : "public",
            folder: area === "personal" ? folder : undefined,
          });
        } catch (error) {
          failed.push(
            row.title +
              " · " +
              (error instanceof Error ? error.message : "保存失败")
          );
        }
      }
      return [
        "已保存 " +
          (chosen.length - failed.length) +
          " 份，失败 " +
          failed.length +
          " 份",
        ...failed,
      ].join("\n");
    },
    onSuccess: async (result) => {
      setProgress(result);
      dialog.current?.close();
      await client.invalidateQueries();
    },
  });
  const disabled =
    publish.isPending || !chosen.length || !area || (hints && !decision);
  return (
    <>
      {!!ready.length && (
        <div className="hub-row">
          <b>提炼完成 · {ready.length} 份待入库</b>
          <button
            className="act"
            disabled={publish.isPending}
            onClick={() => {
              setSnapshot(ready);
              select(ready.map((r) => r.id));
              setFolder("");
              setArea("");
              decide("");
              setProgress("");
              dialog.current?.showModal();
            }}
          >
            选择保存位置
          </button>
        </div>
      )}
      {progress && (
        <p role="status" className="whitespace-pre-wrap wrap-anywhere">
          {progress}
        </p>
      )}
      <dialog
        className="upload-preview"
        ref={dialog}
        aria-label="批量保存原件和提炼结果"
        onCancel={(e) => {
          if (publish.isPending) e.preventDefault();
        }}
      >
        <h2 className="pt-4">保存原件和提炼结果 · {chosen.length} 份</h2>
        <p className="text-muted">
          原件与项目路径完整保存，清理只影响阅读版。未选文件继续暂存。
        </p>
        <fieldset disabled={publish.isPending} className="space-y-3">
          <button
            className="act"
            onClick={() =>
              select(
                ids.length === snapshot.length ? [] : snapshot.map((r) => r.id)
              )
            }
          >
            {ids.length === snapshot.length ? "取消全选" : "全选"}
          </button>
          <div className="max-h-56 overflow-y-auto divide-y divide-line">
            {snapshot.map((r) => (
              <div key={r.id} className="py-2">
                <label>
                  <input
                    type="checkbox"
                    checked={ids.includes(r.id)}
                    onChange={(e) =>
                      select(
                        e.target.checked
                          ? [...ids, r.id]
                          : ids.filter((id) => id !== r.id)
                      )
                    }
                  />{" "}
                  {[r.project, r.title].filter(Boolean).join("/")}
                </label>
                {!!r.review?.paragraphs?.length && (
                  <details>
                    <summary>拟隐藏 {r.review.paragraphs.length} 段</summary>
                    {r.review.paragraphs.map((p) => (
                      <p key={p.line + "-" + p.part}>
                        {p.reason} · {p.text}
                      </p>
                    ))}
                  </details>
                )}
              </div>
            ))}
          </div>
          {hints && (
            <div className="hub-row">
              {[
                ["reject", "保留完整阅读版"],
                ["accept", "接受所选清理方案"],
              ].map(([value, label]) => (
                <label key={value}>
                  <input
                    type="radio"
                    checked={decision === value}
                    onChange={() => decide(value)}
                  />{" "}
                  {label}
                </label>
              ))}
            </div>
          )}
          <div className="hub-row">
            存入
            {["public", "personal"].map((value) => (
              <button
                key={value}
                className="act"
                aria-pressed={area === value}
                onClick={() => setArea(value)}
              >
                {value === "personal" ? "个人库" : "知识库"}
              </button>
            ))}
          </div>
          {area === "personal" && (
            <PersonalFolders value={folder} select={setFolder} />
          )}
        </fieldset>
        <div className="hub-row justify-end">
          <button
            className="act"
            disabled={publish.isPending}
            onClick={() => dialog.current?.close()}
          >
            取消
          </button>
          <button
            className="act primary"
            disabled={disabled}
            onClick={() => publish.mutate()}
          >
            {publish.isPending ? progress : "确认保存 " + chosen.length + " 份"}
          </button>
        </div>
      </dialog>
    </>
  );
}
