/**
 * @function 仅缩短展示名，筛选与写操作始终使用原始路径，保留项目名中的横线
 * @param path 客户端提供的路径、编码目录名或工作区摘要
 * @param names 当前知识库的用户自定义名称
 * @return 目录短名，无法还原的工作区保留八位标识
 */
export function projectName(
  path?: string | null,
  names?: Record<string, string>
) {
  if (!path) return "未指定项目";
  if (names && Object.hasOwn(names, path)) return names[path];
  const base =
    path
      .replace(/[\\/]+$/, "")
      .split(/[\\/]/)
      .pop() || path;
  const clean = base.replace(
    /^-?(?:[a-z]--?)?(?:users|home)-[^-]+-(?:(?:desktop|documents|downloads)-(?:zero-|fs-)?|projects-|workspace-|code-|cursor-skills-)?/i,
    ""
  );
  if (/^[a-f0-9]{24,64}$/i.test(clean)) return "工作区 · " + clean.slice(0, 8);
  return clean || base;
}
