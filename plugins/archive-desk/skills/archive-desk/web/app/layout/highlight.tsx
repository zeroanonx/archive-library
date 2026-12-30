/** @function 按字面量分割查询词，避免把标点解释为正则语法
 * @param text 原始文本节点
 * @param keyword 非空查询词
 * @return 奇数位为命中片段的文本序列
 */
function fragments(text: string, keyword: string) {
  return text.split(
    new RegExp("(" + keyword.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi")
  );
}

/** @function 高亮标题、摘要与补丁，保留原始大小写
 * @param props 展示文本和当前关键词
 * @return React 文本与标记节点
 */
export function Highlight(props: { text: string; keyword: string }) {
  return props.keyword
    ? fragments(props.text, props.keyword).map((part, i) =>
        i % 2 ? <mark key={i}>{part}</mark> : part
      )
    : props.text;
}

type Node = {
  type: string;
  value?: string;
  children?: Node[];
  tagName?: string;
  properties?: Record<string, string>;
};
/** @function 在 Markdown 完成解析后标记文本，不改链接地址、代码语法或图片属性
 * @param keyword 当前查询词
 * @return 只处理文本的语法树插件
 */
export function matches(keyword: string) {
  return () =>
    function visit(node: Node) {
      if (!keyword || !node.children) return;
      node.children = node.children.flatMap((child): Node[] => {
        if (child.type !== "text" || !child.value) {
          visit(child);
          return [child];
        }
        return fragments(child.value, keyword).map((value, i) => {
          const text = { type: "text", value };
          return i % 2
            ? {
                type: "element",
                tagName: "mark",
                properties: {},
                children: [text],
              }
            : text;
        });
      });
    };
}
