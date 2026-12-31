import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** @function 按传入顺序合并条件类名，后传的 Tailwind 样式覆盖冲突项
 * @param inputs 组件基础类名和可选状态类名
 * @return 可传给 className 的字符串
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
