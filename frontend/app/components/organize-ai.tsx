"use client";
import { TaskActions } from "@/components/task-actions";
import type { Operation } from "@/type";

/** *********************************** S 宿主整理 **************************************** */
/** @function 按本次上传或全库待处理版本创建整理任务
 * @param props 限定本批文件，省略时按全库增量生成
 * @return 整理任务提交与复制操作
 */
export function OrganizeAI(props: { documents?: Operation["documents"] }) {
  return (
    <div className="hub-row">
      <b>{props.documents ? "AI 整理本批文件" : "AI 整理全库增量"}</b>
      <TaskActions
        operation={{ action: "organize", documents: props.documents }}
      />
    </div>
  );
}
/** *********************************** E 宿主整理 **************************************** */
