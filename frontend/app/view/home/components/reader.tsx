import { ProjectLabel } from "@/components/ui/project-label";
import { TaskProgress } from "@/components/ui/task-progress";

import { Highlight } from "@/components/ui/highlight";
import { ToggleGroup, Collapsible } from "radix-ui";
import {
  CalendarDays,
  GitBranch,
  ChevronDown,
  UserRound,
  FileDiff,
  ArrowDown,
  MessagesSquare,
  Layers,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { clientOf, sessionTitle } from "@/utils";
import { clientNames } from "@/constants";
import { read } from "@/api";
import type { Session, Message } from "@/type";

import { Body } from "@/view/home/components/preview";

import { ClientIcon } from "@/components/client-icon";

/** *********************************** S 阅读定位 **************************************** */
/**
 * @function 选中会话后按行序查看对话或补丁，切换类型后从首个命中重新定位
 * @param props 已选择的会话元数据及当前搜索词
 * @return 阅读区和加载、错误、无内容状态
 */
export function Reader(props: {
  session: Session;
  keyword: string;
  names?: Record<string, string>;
  chineseNames?: Record<string, string>;
}) {
  const { session, keyword } = props;
  const [mode, setMode] = useState("all");
  const [index, setIndex] = useState(0);
  const thread = useRef<HTMLDivElement>(null);
  const { data, error, isPending } = useQuery({
    queryKey: ["messages", session.id],
    queryFn: ({ signal }) => read("messages", { id: session.id }, signal),
  });
  const source = clientOf(session.id);
  const clientName = clientNames.get(source) || source;
  const pictures = useQuery({
    queryKey: ["pictures", session.id, session.signature],
    queryFn: ({ signal }) => read("pictures", { id: session.id }, signal),
    enabled: source === "codex" && !!data,
  });
  // 部分历史索引只有文字，纯图消息需按原始行序补回，不回写搜索库。
  const merged = new Map<number, Message>(data?.map((m) => [m.line, m]));
  for (const part of pictures.data || []) {
    const original = merged.get(part.line);
    if (!original || original.role === "user")
      merged.set(part.line, {
        ...(original || {
          line: part.line,
          time: part.time,
          role: "user",
          body: "",
        }),
        images: part.count,
      });
  }
  const messages = Array.from(merged.values())
    .sort((a, b) => a.line - b.line)
    .filter(
      (m) =>
        mode === "all" || (mode === "patch") === (m.role === "patch_attempt")
    );
  const hits = messages.filter(
    (m) => keyword && m.body.toLowerCase().includes(keyword.toLowerCase())
  );
  const current = hits.length ? hits[index % hits.length].line : undefined;
  useEffect(() => {
    const pane = thread.current;
    if (!pane) return;
    // 原文跳转只消费目标会话的行号，避免异步加载其他会话时误定位。
    const link = sessionStorage.getItem("archive-line");
    const line = link?.startsWith(session.id + ":")
      ? Number(link.slice(session.id.length + 1))
      : 0;
    if (data && line) sessionStorage.removeItem("archive-line");
    const target = line
      ? pane.querySelector<HTMLElement>(`[data-line="${line}"]`)
      : pane.querySelector<HTMLElement>(".hit");
    pane.scrollTop = target ? target.offsetTop - 16 : 0;
  }, [current, mode, data, session.id]);
  return (
    <>
      <header className="border-b border-line px-5 lg:px-9 pt-5 lg:pt-5">
        <Collapsible.Root>
          <Collapsible.Trigger className="flex items-center gap-2 text-xs text-muted max-w-full hover:text-accent group">
            <span className="shrink-0 max-w-[35%] truncate">{clientName}</span>
            <span aria-hidden>/</span>
            <ProjectLabel
              layout="inline"
              path={session.project}
              library={props}
            />
            <ChevronDown
              size={14}
              className="group-data-[state=open]:rotate-180"
            />
          </Collapsible.Trigger>
          <Collapsible.Content className="mt-2 text-xs text-muted break-all max-h-24 overflow-auto leading-6">
            {session.project}
            <br />
            {session.branch}
            <br />
            {session.title}
          </Collapsible.Content>
        </Collapsible.Root>
        <h1
          title={session.title || ""}
          className="mt-3 text-[18px] lg:text-[20px] font-semibold tracking-tight line-clamp-2 break-all leading-snug"
        >
          <Highlight
            text={
              session.alias ||
              session.aiTitle ||
              sessionTitle(session.title, !keyword)
            }
            keyword={keyword}
          />
        </h1>
        <div className="flex items-center text-muted gap-2 text-xs mt-3">
          <CalendarDays size={14} />
          <span className="shrink-0">
            归档{" "}
            {session.archived?.slice(0, 16).replace("T", " ") || "日期未知"}
          </span>
          {session.branch && (
            <>
              <GitBranch size={14} className="ml-2" />
              <span className="truncate" title={session.branch}>
                {session.branch}
              </span>
            </>
          )}
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <ToggleGroup.Root
            type="single"
            aria-label="记录类型"
            value={mode}
            onValueChange={(v) => {
              if (v) {
                setMode(v);
                setIndex(0);
              }
            }}
            className="modes"
          >
            {[
              { key: "all", text: "全部记录", Icon: Layers },
              { key: "chat", text: "对话", Icon: MessagesSquare },
              { key: "patch", text: "代码补丁", Icon: FileDiff },
            ]
              .filter(
                ({ key }) =>
                  key === "all" || data?.some((m) => m.role === "patch_attempt")
              )
              .map(({ key, text, Icon }) => (
                <ToggleGroup.Item
                  key={key}
                  value={key}
                  data-mode={key}
                  className="tab"
                >
                  <Icon size={15} />
                  {text}
                </ToggleGroup.Item>
              ))}
          </ToggleGroup.Root>
          {hits.length > 0 && (
            <button
              id="next"
              className="flex gap-1 items-center text-xs text-accent pb-2"
              aria-label="下一条匹配消息"
              onClick={() => setIndex((index + 1) % hits.length)}
            >
              {(index % hits.length) + 1} / {hits.length}
              <ArrowDown size={14} />
            </button>
          )}
        </div>
      </header>
      <div
        id="thread"
        ref={thread}
        className="relative flex-1 overflow-auto px-5 lg:px-9 py-6"
      >
        {(pictures.data === null || pictures.error) && (
          <p className="text-muted text-xs mb-5">
            原始归档已变化或无法读取，附件暂不可用。请同步后重试。
          </p>
        )}
        {isPending ? (
          <TaskProgress label="正在读取会话" />
        ) : error ? (
          <div role="alert">{error.message} · 点击刷新重试</div>
        ) : !messages.length ? (
          <p className="text-center mt-16 text-muted">此会话没有对应记录</p>
        ) : (
          messages.map((message) => {
            const patch = message.role === "patch_attempt";
            const user = message.role === "user";
            const Icon = patch ? FileDiff : user ? UserRound : null;
            return (
              <div
                key={message.line}
                data-line={message.line}
                className={
                  "message " +
                  (patch ? "patch" : user ? "user" : "assistant") +
                  (message.line === current ? " hit" : "")
                }
              >
                <div className="avatar">
                  {Icon ? <Icon size={16} /> : <ClientIcon source={source} />}
                </div>
                <div className="byline flex max-w-full flex-wrap items-center gap-x-2 min-h-8">
                  <b className="font-semibold break-words min-w-0">
                    {patch ? "补丁尝试" : user ? "我" : clientName}
                  </b>
                  <time className="text-xs text-muted tabular-nums">
                    {message.time?.slice(0, 19).replace("T", " ") || "时间未知"}
                  </time>
                </div>
                <Body id={session.id} message={message} keyword={keyword} />
              </div>
            );
          })
        )}
      </div>
    </>
  );
}
/** *********************************** E 阅读定位 **************************************** */
