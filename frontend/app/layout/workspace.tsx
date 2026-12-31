"use client";
import { useState } from "react";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Archive,
  BookOpen,
  Activity,
  HardDrive,
  FolderPen,
  ListChecks,
  ArrowLeft,
  Import,
  Monitor,
  Settings2,
  Trash2,
  RefreshCw,
  Library,
  Star,
  ArrowUpRight,
  Menu,
  X,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { read } from "@/api";
import "@/assets/styles/workspace.css";

/** @constant 分组内的地址与本机服务允许的静态入口一一对应 */
const groups = [
  {
    title: "知识库",
    pages: [
      ["knowledge", "知识中心", BookOpen],
      ["projects", "项目目录", FolderPen],
      ["cleanup", "智能清理", ListChecks],
      ["diagnostics", "健康检查", Activity],
    ],
  },
  {
    title: "数据接入",
    pages: [
      ["clients", "客户端管理", Monitor],
      ["collect", "选择收录", Import],
      ["sync", "同步管理", RefreshCw],
    ],
  },
  {
    title: "归档维护",
    pages: [
      ["tools", "归档工具", Library],
      ["storage", "同步与备份", HardDrive],
      ["trash", "回收站", Trash2],
      ["settings", "系统设置", Settings2],
    ],
  },
] as const;

/**
 * @function 各管理页共享导航和索引状态
 * @param props 由文件路由提供当前页面
 * @return 支持缩减动画的响应式管理工作区
 */
export default function Workspace(props: { children: React.ReactNode }) {
  const path = usePathname();
  const [expanded, setExpanded] = useState(false);
  const reduce = useReducedMotion();
  const overview = useQuery({
    queryKey: ["dashboard"],
    queryFn: ({ signal }) => read("dashboard", {}, signal),
  });
  const data = overview.data;
  const slug = path.split("/").pop();
  const group = groups.find((g) => g.pages.some(([key]) => key === slug));
  const current = group?.pages.find(([key]) => key === slug);
  return (
    <div className="desk-hub">
      <aside
        className="hub-rail"
        onKeyDown={(event) => {
          if (event.key === "Escape") setExpanded(false);
        }}
      >
        <div className="hub-brand">
          <button className="hub-logo" onClick={() => location.assign("/")}>
            <span>
              <Archive size={18} />
            </span>
            Archive Desk
          </button>
          <button
            className="hub-trigger"
            aria-controls="hub-navigation"
            aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? <X size={17} /> : <Menu size={17} />}工作区
          </button>
        </div>
        <nav id="hub-navigation" aria-label="工作区" data-expanded={expanded}>
          <button onClick={() => location.assign("/")} className="hub-back">
            <ArrowLeft size={16} />
            全部会话
          </button>
          {groups.map(({ title, pages }) => (
            <div key={title} className="hub-menu">
              <div className="hub-label">{title}</div>
              {pages.map(([key, label, Icon]) => (
                <a
                  key={key}
                  href={"/workspace/" + key}
                  aria-current={slug === key ? "page" : undefined}
                >
                  <Icon size={16} />
                  {label}
                </a>
              ))}
            </div>
          ))}
          <a
            className="hub-star"
            href="https://github.com/zeroanonx/archive-library"
            target="_blank"
            rel="noopener noreferrer"
            title="在 GitHub 仓库页面点击 Star 支持 Archive Desk"
          >
            <Star size={16} />
            点个赞吧<span className="ml-auto text-xs">GitHub</span>
            <ArrowUpRight size={13} />
          </a>
        </nav>
      </aside>
      <main className="hub-content">
        <motion.div
          key={path}
          initial={false}
          animate={reduce ? {} : { opacity: [0.6, 1], y: [5, 0] }}
          transition={{ duration: 0.2 }}
        >
          <header className="hub-heading">
            <div className="hub-kicker">
              工作区 <span>/</span> {group?.title}
            </div>
            <h1>{current?.[1]}</h1>
            {data && (
              <div className="hub-metrics">
                {data.sessions.toLocaleString()} 条会话 ·{" "}
                {data.messages.toLocaleString()} 条记录 ·{" "}
                {data.characters.toLocaleString()} 字 ·{" "}
                {(data.size / 1048576).toFixed(1)} MB
              </div>
            )}
          </header>
          {overview.error ? (
            <p role="alert">{overview.error.message}</p>
          ) : (
            props.children
          )}
        </motion.div>
      </main>
    </div>
  );
}
