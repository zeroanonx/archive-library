import { readdirSync, readFileSync } from "node:fs";
import { Providers } from "@/providers";
import "@/assets/styles/globals.css";

// 静态导出时内嵌插件图标，离线浏览不依赖额外的静态资源路由。
const logo = readFileSync("app/assets/icons/archive.svg", "base64");
const iconDirectory = "app/assets/clients";
const clientIcons = Object.fromEntries(
  readdirSync(iconDirectory)
    .filter((file) => file.endsWith(".svg"))
    .map((file) => [
      file.slice(0, -4),
      "data:image/svg+xml;base64," +
        readFileSync(iconDirectory + "/" + file, "base64"),
    ])
);
export const metadata = {
  icons: { icon: "data:image/svg+xml;base64," + logo },
  title: "Archive Desk · 归档浏览",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="zh-CN"
      data-mode="system"
      data-accent="ink"
      suppressHydrationWarning
    >
      <head>
        {/* 本机服务每次启动端口不同。首屏仅恢复外观枚举，访问凭证仍保存在当前标签页。 */}
        <script
          dangerouslySetInnerHTML={{
            __html: `const appearance = document.cookie.match(/(?:^|; *)archiveDeskAppearance=(light|dark|system)-(ink|blue|green|violet|rust|rose)(?:;|$)/);
if (appearance) {
 document.documentElement.dataset.mode = appearance[1];
 document.documentElement.dataset.accent = appearance[2];
}`,
          }}
        />
      </head>
      <body>
        <Providers clientIcons={clientIcons}>{children}</Providers>
      </body>
    </html>
  );
}
