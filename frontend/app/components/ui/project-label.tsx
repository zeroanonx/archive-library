import { projectName } from "@/utils";
import type { Library } from "@/type";

/** @function 按原始路径分别查找项目显示名与中文名，缺少中文名时仅显示首行
 * @param props 原路径、名称映射和排版方式。会话列表用短名，阅读区并排显示双语名称
 * @return 项目名和中文副标题，悬停可核实路径
 */
export function ProjectLabel(props: {
  path?: string | null;
  library?: Pick<Library, "names" | "chineseNames">;
  layout?: "compact" | "inline";
  display?: string;
  chinese?: string;
}) {
  const name = props.display || projectName(props.path, props.library?.names);
  const chinese =
    props.chinese || props.library?.chineseNames?.[props.path || ""];
  const title = [name, chinese, props.path].filter(Boolean).join("\n");
  if (props.layout) {
    return (
      <span className="min-w-0 truncate" title={title}>
        {chinese || name}
        {props.layout === "inline" && chinese && chinese !== name && (
          <span className="ml-2 font-normal text-muted">{name}</span>
        )}
      </span>
    );
  }
  return (
    <span
      className="inline-flex min-w-0 max-w-full flex-col text-left align-middle"
      title={title}
    >
      <span className="truncate">{name}</span>
      {chinese && chinese !== name && (
        <small className="truncate text-[11px] leading-[15px] text-muted font-normal">
          {chinese}
        </small>
      )}
    </span>
  );
}
