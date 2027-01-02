"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Folder, FolderPlus } from "lucide-react";
import { read } from "@/api";
import { useAction } from "@/hooks";

/** @function 在个人库浏览和上传保存时复用文件夹列表，创建后选中新目录
 * @param props 当前目录、切换回调、禁用状态、可选搜索栏及保存弹窗的操作，空 ID 对应根目录
 * @return 文件夹选择及新建表单
 */
export function PersonalFolders(props: {
  value: string;
  select: (id: string) => void;
  disabled?: boolean;
  search?: React.ReactNode;
  confirm?: () => void;
  cancel?: () => void;
}) {
  const [creating, setCreating] = useState(false);
  const create = useAction();
  const folders = useQuery({
    queryKey: ["personal-folders"],
    queryFn: ({ signal }) => read("personal-folders", {}, signal),
  });
  return (
    <div className="folder-toolbar">
      <fieldset
        disabled={props.disabled || create.isPending}
        className="folder-list"
        aria-label="个人库文件夹"
      >
        <button
          type="button"
          aria-pressed={props.value === ""}
          onClick={() => props.select("")}
        >
          <Folder size={15} />
          根目录
        </button>
        {folders.data?.rows.map((folder) => (
          <button
            key={folder.id}
            type="button"
            className="inline-flex max-w-full items-center gap-1.5"
            aria-pressed={props.value === folder.id}
            onClick={() => props.select(folder.id)}
          >
            <Folder size={15} className="shrink-0" />
            <span className="truncate" title={folder.name}>
              {folder.name}
            </span>
            <span className="text-xs">{folder.total}</span>
          </button>
        ))}
      </fieldset>
      <div className="hub-row">
        {props.search}
        <button
          type="button"
          className="act ml-auto"
          disabled={props.disabled || creating || create.isPending}
          onClick={() => setCreating(true)}
        >
          <FolderPlus size={16} />
          新建文件夹
        </button>
      </div>
      {creating && (
        <form
          className="col-span-full"
          onSubmit={(e) => {
            e.preventDefault();
            const name = String(
              new FormData(e.currentTarget).get("name")
            ).trim();
            create.mutate(
              { action: "create_folder", name },
              {
                onSuccess: (result) => {
                  if (result.id) props.select(result.id);
                  setCreating(false);
                },
              }
            );
          }}
        >
          <fieldset
            className="hub-row justify-end"
            disabled={props.disabled || create.isPending}
          >
            <input
              autoFocus
              required
              maxLength={100}
              className="field flex-1 sm:max-w-72"
              name="name"
              placeholder="文件夹名称"
              aria-label="文件夹名称"
            />
            <button className="act primary">创建</button>
            <button
              className="act"
              type="button"
              onClick={() => {
                create.reset();
                setCreating(false);
              }}
            >
              取消
            </button>
          </fieldset>
        </form>
      )}
      {(create.error || folders.error) && (
        <p role="alert">{(create.error || folders.error)?.message}</p>
      )}
      {props.confirm && (
        <fieldset
          className="hub-row justify-end pt-2"
          disabled={props.disabled || create.isPending}
        >
          <button type="button" className="act" onClick={props.cancel}>
            取消
          </button>
          <button
            type="button"
            className="act primary"
            disabled={creating || folders.isPending}
            onClick={props.confirm}
          >
            保存到所选目录
          </button>
        </fieldset>
      )}
    </div>
  );
}
