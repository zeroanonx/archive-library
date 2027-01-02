import { sessionTitle } from "@/utils";
import type { Responses } from "@/type";
import type { Operation, Outcome, Session } from "@/type";

/** *********************************** S 本机归档请求 **************************************** */
/** @function 只从当前标签页读取临时凭证，避免在模块初始化时缓存旧值
 * @return 本机接口的 Authorization 请求头值
 */
function authorization() {
  return "Bearer " + sessionStorage.getItem("access");
}

/**
 * @api 首次访问后从地址栏移除凭证，仅当前标签页刷新时复用
 * @param route 索引只读接口
 * @param params 搜索条件或会话 ID
 * @param signal 由 React Query 在切换查询或卸载时取消
 * @return 对应接口的数据，失败由页面提供重试
 */
export async function read<T extends keyof Responses>(
  route: T,
  params: Record<string, string>,
  signal: AbortSignal
): Promise<Responses[T]> {
  if (location.hash) {
    sessionStorage.setItem("access", location.hash.slice(1));
    history.replaceState(
      history.state,
      "",
      location.pathname + location.search
    );
  }
  const response = await fetch(
    "/" + route + "?" + new URLSearchParams(params),
    {
      signal,
      headers: { Authorization: authorization() },
    }
  );
  if (response.status === 403)
    throw Error("凭证已失效，请从启动终端重新打开临时链接。");
  if (response.status === 409) throw Error(await response.text());
  if (!response.ok) throw Error("索引暂时不可用，请检查数据库后刷新。");
  return response.json();
}

/**
 * @api 仅提交用户选定的 ID 与索引版本，来源路径由服务端解析
 * @param operation 单次管理请求，写操作不自动重试
 * @return 操作结果及逐条失败原因，权限和连接异常交给管理窗口
 */
export async function manage(operation: Operation): Promise<Outcome> {
  const response = await fetch(
    ["import_document", "stage_document", "personal_write"].includes(
      operation.action
    )
      ? "/import-document"
      : "/manage",
    {
      method: "POST",
      headers: {
        Authorization: authorization(),
        "Content-Type": "application/json",
      },
      // 输入框失焦后可能立即跳转工作区，允许名称保存请求在离页后完成。
      keepalive: operation.action === "project-name",
      body: JSON.stringify(operation),
    }
  );
  if (response.status === 403) throw Error("凭证失效，请重新打开归档后台");
  if (!response.headers.get("Content-Type")?.includes("application/json"))
    throw Error("服务不可用，请刷新检查操作结果");
  const result = await response.json();
  if (!response.ok) throw Error(result.message);
  return result;
}

/**
 * @api 通过当前标签页凭证下载索引内容，失败由导出按钮展示
 * @param format 单条 md、pdf、json、上传原件 original 或全库 zip
 * @param images 有可读原图时打包 ZIP，文件后缀跟随实际响应
 * @param row 全库下载时省略
 * @param redact 脱敏下载时强制排除图片原件
 */
export async function download(
  format: string,
  images: boolean,
  row?: Pick<Session, "id" | "title" | "alias">,
  redact = false
) {
  const params = new URLSearchParams({ format, images: images ? "1" : "0" });
  if (redact) params.set("redact", "1");
  if (row) params.set("id", row.id);
  const response = await fetch("/export?" + params, {
    headers: { Authorization: authorization() },
  });
  if (!response.ok)
    throw Error(
      response.status === 409
        ? await response.text()
        : "导出失败，请刷新会话后重试"
    );
  const a = document.createElement("a");
  const url = URL.createObjectURL(await response.blob());
  a.href = url;
  a.download =
    format === "original" && row?.title
      ? row.title
      : (row && !redact
          ? (row.alias || sessionTitle(row.title))
              .replace(/[^\p{L}\p{N}._-]+/gu, "_")
              .slice(0, 48)
          : "ArchiveDesk") +
        "." +
        (response.headers.get("Content-Type")?.startsWith("application/zip")
          ? "zip"
          : format);
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

/** @api 从已鉴权的原件导出接口按需读取文件，不使用外部预览服务
 * @param id 当前在库资料的完整 ID
 * @param signal 关闭预览时取消请求
 * @return 已校验的原始字节与文件名，失败由弹窗提示
 */
export async function readOriginal(id: string, signal: AbortSignal) {
  const response = await fetch(
    "/export?" + new URLSearchParams({ format: "original", id }),
    { signal, headers: { Authorization: authorization() } }
  );
  if (!response.ok)
    throw Error(
      response.status === 409
        ? await response.text()
        : "无法读取原件，请刷新重试"
    );
  const filename = response.headers
    .get("Content-Disposition")
    ?.split("UTF-8''")[1];
  return {
    name: filename ? decodeURIComponent(filename) : "原件",
    blob: await response.blob(),
  };
}

/** @api 仅请求归档中的本机图片，资源不可用时由预览组件呈现失败状态
 * @param image 消息位置及附件序号或正文图片引用
 * @param signal 切换会话或卸载时取消读取
 * @return 可用于创建预览地址的原始图片
 */
export async function readPicture(
  image: { id: string; line: number; slot?: number; src?: string },
  signal: AbortSignal
): Promise<Blob> {
  const { id, line, slot, src } = image;
  const params = new URLSearchParams({ id, line: String(line) });
  if (slot !== undefined) params.set("slot", String(slot));
  else params.set("src", src || "");
  const response = await fetch("/picture?" + params, {
    signal,
    headers: { Authorization: authorization() },
  });
  if (response.status !== 200) throw Error("图片不可用");
  return response.blob();
}
/** *********************************** E 本机归档请求 **************************************** */
