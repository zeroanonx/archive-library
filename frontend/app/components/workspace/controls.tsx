"use client";
import { DocumentOriginal } from "@/components/document-original";
import { Switch } from "@base-ui/react/switch";

/** @function 切换当前页面布尔选项，使用可键盘操作的受控开关
 * @param props 显示名、状态及变更回调
 * @return 带可访问名称的开关
 */
export function Toggle(props: {
  label: string;
  value: boolean;
  change: (value: boolean) => void;
}) {
  return (
    <label className="hub-row">
      <Switch.Root
        aria-label={props.label}
        className="hub-switch"
        checked={props.value}
        onCheckedChange={props.change}
      >
        <Switch.Thumb />
      </Switch.Root>
      {props.label}
    </label>
  );
}
/** @function 同标签页定位原始记录，避免把会话 ID 加入浏览历史
 * @param props 指向已收录的完整 ID、可选证据行、链接文案及是否已单独展示预览入口
 * @return 阅读定位按钮和上传资料的原件入口
 */
export function Source(props: {
  id: string;
  line?: number | null;
  label?: string;
  separatePreview?: boolean;
}) {
  return (
    <>
      <button
        className="hub-action source-link"
        onClick={() => {
          sessionStorage.setItem("archive-target", props.id);
          if (props.line)
            sessionStorage.setItem("archive-line", props.id + ":" + props.line);
          location.assign("/");
        }}
      >
        {props.label || "查看原文"}
      </button>
      {!props.separatePreview && props.id.startsWith("documents:") && (
        <DocumentOriginal id={props.id} />
      )}
    </>
  );
}
