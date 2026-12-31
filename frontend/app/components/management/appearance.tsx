import { TaskProgress } from "@/components/ui/task-progress";
import { useState } from "react";
import { Check, Monitor, Moon, Palette, Sun } from "lucide-react";
import { ToggleGroup } from "radix-ui";
import { useMutation } from "@tanstack/react-query";
import { manage } from "@/api";

/** @enum 外观选项与首屏脚本中的偏好值对应 */
const tones = [
  ["ink", "石墨"],
  ["blue", "海蓝"],
  ["green", "松绿"],
  ["violet", "鸢紫"],
  ["rust", "陶橙"],
  ["rose", "莓红"],
];

/**
 * @function 设置窗口打开时读取当前外观，选择立即生效并跨本机服务端口保留
 * @return 明暗模式和强调色的两组单选控件
 */
export function Appearance() {
  const [mode, setMode] = useState(
    () => document.documentElement.dataset.mode || "system"
  );
  const [accent, setAccent] = useState(
    () => document.documentElement.dataset.accent || "ink"
  );
  // 串行保存，避免快速切换时较早的请求覆盖最新选择。浏览器仍即时预览。
  const preference = useMutation({
    scope: { id: "archive-appearance" },
    mutationFn: manage,
  });
  /**
   * @function 更新浏览器外观并与 MCP 共用本机偏好，忽略重复点击产生的取消选择
   * @param nextMode 浅色、深色或跟随系统
   * @param nextAccent 预设强调色
   */
  function apply(nextMode: string, nextAccent: string) {
    if (!nextMode || !nextAccent) return;
    preference.mutate({
      action: "appearance",
      mode: nextMode,
      accent: nextAccent,
    });
    setMode(nextMode);
    setAccent(nextAccent);
    document.documentElement.dataset.mode = nextMode;
    document.documentElement.dataset.accent = nextAccent;
    document.cookie =
      "archiveDeskAppearance=" +
      nextMode +
      "-" +
      nextAccent +
      "; Path=/; Max-Age=31536000; SameSite=Strict";
  }
  return (
    <section className="setting-group">
      <h3>
        <Palette size={17} />
        外观
      </h3>
      <ToggleGroup.Root
        aria-label="外观模式"
        type="single"
        className="modes"
        value={mode}
        onValueChange={(v) => apply(v, accent)}
      >
        {[
          { id: "light", name: "浅色", Icon: Sun },
          { id: "dark", name: "深色", Icon: Moon },
          { id: "system", name: "跟随系统", Icon: Monitor },
        ].map(({ id, name, Icon }) => (
          <ToggleGroup.Item
            key={id}
            className="tab justify-center flex-1 whitespace-nowrap"
            value={id}
          >
            <Icon className="max-sm:hidden" size={15} />
            {name}
          </ToggleGroup.Item>
        ))}
      </ToggleGroup.Root>
      <ToggleGroup.Root
        aria-label="主题色"
        type="single"
        value={accent}
        onValueChange={(v) => apply(mode, v)}
        className="tones"
      >
        {tones.map(([key, label]) => (
          <ToggleGroup.Item key={key} value={key} data-accent={key}>
            <span>{accent === key && <Check size={14} strokeWidth={3} />}</span>
            {label}
          </ToggleGroup.Item>
        ))}
      </ToggleGroup.Root>
      {preference.isPending && <TaskProgress label="正在保存外观" />}
      {preference.error && (
        <p className="text-critical" role="alert">
          外观未同步到本机设置。{preference.error.message}
        </p>
      )}
    </section>
  );
}
