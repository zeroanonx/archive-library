import Link from "next/link";

/** @function 失效的工作区地址提供回到会话首页的入口
 * @return 使用当前主题的缺页提示
 */
export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-surface p-6 text-center text-ink">
      <h1 className="text-2xl font-semibold">找不到这个页面</h1>
      <p className="text-sm text-muted">请检查访问地址，或返回归档列表。</p>
      <Link
        href="/"
        prefetch={false}
        className="rounded-lg bg-accent px-4 py-2 text-sm text-on-accent"
      >
        返回会话
      </Link>
    </main>
  );
}
