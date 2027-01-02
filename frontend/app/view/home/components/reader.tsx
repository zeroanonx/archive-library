import { DocumentOriginal } from "@/components/document-original";
import { ProjectLabel } from "@/components/ui/project-label";
import { TaskProgress } from "@/components/ui/task-progress";

import { Highlight } from "@/components/ui/highlight";
import { ToggleGroup, Collapsible } from "radix-ui";
import {
  CalendarDays,
  Download,
  FileText,
  GitBranch,
  ChevronDown,
  UserRound,
  FileDiff,
  ArrowDown,
  MessagesSquare,
  Layers,
} from "lucide-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { clientOf, sessionTitle } from "@/utils";
import { clientNames } from "@/constants";
import { useAction } from "@/hooks";
import { download, read } from "@/api";
import type { Session, Message } from "@/type";

import { Body } from "@/view/home/components/preview";

import { ClientIcon } from "@/components/client-icon";

/** *********************************** S 阅读定位 **************************************** */
/**
 * @function 资料默认展示原件，搜索与证据定位优先显示提取文字，普通会话按行查看对话或补丁，切换类型后从首个命中重新定位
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
  const undo = useAction();
  const bookmark = useAction();
  const documentDownload = useMutation({
    mutationFn: () => download("original", false, session),
    retry: false,
  });
  const [local, searchLocal] = useState("");
  const term = local || keyword;
  const progressKey = JSON.stringify([
    "desk-reading",
    session.id,
    session.signature,
  ]);
  // 取证跳转和全文检索必须显示命中所在的原始消息。
  const [original, showOriginal] = useState(
    () =>
      !!keyword ||
      sessionStorage.getItem("archive-line")?.startsWith(session.id + ":") ===
        true
  );
  const source = clientOf(session.id);
  const isDocument = source === "documents";
  const [mode, setMode] = useState(isDocument && !original ? "file" : "all");
  const [index, setIndex] = useState(0);
  const thread = useRef<HTMLDivElement>(null);
  const { data, error, isPending } = useQuery({
    queryKey: ["messages", session.id, session.signature],
    queryFn: ({ signal }) =>
      read("messages", { id: session.id, paragraphs: "1" }, signal),
  });
  const clientName = session.personal
    ? "个人库"
    : isDocument
      ? "上传资料"
      : clientNames.get(source) || source;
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
  const plan = data?.find((m) => m.plan)?.plan;
  const messages = Array.from(merged.values())
    .map((m) =>
      original || !m.hidden || !m.parts
        ? m
        : {
            ...m,
            body: m.parts
              .filter((_, i) => !m.hidden?.includes(i + 1))
              .join("")
              .trimStart(),
          }
    )
    .filter((m) => original || !m.hidden || !!m.body || !!m.images)
    .sort((a, b) => a.line - b.line)
    .filter(
      (m) =>
        mode === "all" || (mode === "patch") === (m.role === "patch_attempt")
    );
  const hits = messages.filter(
    (m) => term && m.body.toLowerCase().includes(term.toLowerCase())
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
    if (!data) return;
    // 仅在没有显式证据跳转和搜索定位时恢复当前标签页的阅读位置。
    pane.scrollTop = target
      ? target.offsetTop - 16
      : Number(sessionStorage.getItem(progressKey + mode) || 0);
    return () => {
      if (!term)
        sessionStorage.setItem(progressKey + mode, String(pane.scrollTop));
    };
  }, [current, mode, data, session.id, term, progressKey]);
  return (
    <>
      <header className="border-b border-line px-5 lg:px-9 pt-5 lg:pt-5">
        <Collapsible.Root>
          <Collapsible.Trigger className="flex items-center gap-2 text-xs text-muted max-w-full hover:text-accent group">
            <span className="shrink-0 max-w-36 truncate">{clientName}</span>
            {!session.personal && (
              <>
                <span aria-hidden>/</span>
                <ProjectLabel
                  layout="inline"
                  path={session.project}
                  library={props}
                />
              </>
            )}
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
        {bookmark.error && <p role="alert">{bookmark.error.message}</p>}
        {plan && (
          <div className="hub-row text-xs">
            <span>
              {original ? "完整原文" : "已清理阅读版"} ·{" "}
              {data?.reduce((n, m) => n + (m.hidden?.length || 0), 0)} 段
            </span>
            <button className="act" onClick={() => showOriginal(!original)}>
              {original ? "返回阅读版" : "查看完整原文"}
            </button>
            <button
              className="act"
              disabled={undo.isPending}
              onClick={() =>
                undo.mutate({
                  action: "paragraphs",
                  mode: "undo",
                  id: session.id,
                  signature: session.signature,
                  plan,
                })
              }
            >
              撤销段落清理
            </button>
            {undo.error && <span role="alert">{undo.error.message}</span>}
          </div>
        )}
        <div className="mt-3 flex items-center gap-3">
          <h1
            title={session.title || ""}
            className="min-w-0 text-[18px] lg:text-[20px] font-semibold tracking-tight line-clamp-2 break-all leading-snug"
          >
            <Highlight
              text={
                (isDocument && session.title) ||
                session.alias ||
                session.aiTitle ||
                sessionTitle(session.title, !keyword)
              }
              keyword={keyword}
            />
          </h1>
          {isDocument && (
            <button
              type="button"
              className="ml-auto inline-flex shrink-0 items-center gap-1.5 rounded-md border border-line px-2.5 h-7 text-xs text-muted hover:bg-soft hover:text-ink disabled:opacity-50"
              disabled={documentDownload.isPending}
              onClick={() => documentDownload.mutate()}
            >
              <Download size={14} />
              {documentDownload.isPending ? "下载中…" : "下载原件"}
            </button>
          )}
        </div>
        {documentDownload.error && (
          <p role="alert">{documentDownload.error.message}</p>
        )}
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
            {(isDocument
              ? [
                  { key: "file", text: "原文件", Icon: FileText },
                  { key: "all", text: "提取文字", Icon: Layers },
                ]
              : [
                  { key: "all", text: "全部记录", Icon: Layers },
                  { key: "chat", text: "对话", Icon: MessagesSquare },
                  { key: "patch", text: "代码补丁", Icon: FileDiff },
                ]
            )
              .filter(
                ({ key }) =>
                  isDocument ||
                  key === "all" ||
                  data?.some((m) => m.role === "patch_attempt")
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
          {mode !== "file" && (
            <>
              <input
                type="search"
                className="field max-w-full"
                aria-label="会话内查找"
                placeholder={keyword || "会话内查找"}
                value={local}
                onChange={(e) => {
                  searchLocal(e.target.value);
                  setIndex(0);
                }}
              />
              {term && !hits.length && <span>无匹配消息</span>}
              {hits.length > 1 && (
                <button
                  aria-label="上一条匹配消息"
                  onClick={() =>
                    setIndex((index + hits.length - 1) % hits.length)
                  }
                >
                  上一条
                </button>
              )}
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
            </>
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
        {mode === "file" ? (
          <DocumentOriginal key={session.id} id={session.id} inline />
        ) : isPending ? (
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
                    {source === "documents"
                      ? "文档正文"
                      : patch
                        ? "补丁尝试"
                        : user
                          ? "我"
                          : clientName}
                  </b>
                  <time className="text-xs text-muted tabular-nums">
                    {message.time?.slice(0, 19).replace("T", " ") || "时间未知"}
                  </time>
                  {message.body && (
                    <button
                      className="hub-action"
                      disabled={bookmark.isPending}
                      onClick={() =>
                        bookmark.mutate({
                          action: "save_card",
                          card: {
                            title:
                              (session.alias ||
                                session.aiTitle ||
                                session.title ||
                                session.id) +
                              " · L" +
                              message.line,
                            kind: "消息收藏",
                            status: "仅供参考",
                            body: message.body.slice(0, 240),
                            aliases: [],
                            ids: [session.id],
                            paths: session.project ? [session.project] : [],
                            evidence: [
                              {
                                id: session.id,
                                signature: session.signature,
                                line: message.line,
                              },
                            ],
                          },
                        })
                      }
                    >
                      收藏到专题
                    </button>
                  )}
                  {message.body && (
                    <a
                      className="hub-action"
                      onClick={() =>
                        sessionStorage.setItem(
                          "desk-evidence",
                          JSON.stringify({
                            ids: session.id,
                            body: message.body,
                            evidence: [
                              {
                                id: session.id,
                                signature: session.signature,
                                line: message.line,
                              },
                            ],
                          })
                        )
                      }
                      href={
                        "/workspace/notebook?" +
                        new URLSearchParams({
                          ids: session.id,
                          kind: "摘录",
                          draft: "1",
                        })
                      }
                    >
                      摘录与批注
                    </a>
                  )}
                </div>
                <Body id={session.id} message={message} keyword={term} />
              </div>
            );
          })
        )}
      </div>
    </>
  );
}
/** *********************************** E 阅读定位 **************************************** */
