import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    files: ["app/**/*.{ts,tsx}"],
    ignores: ["app/api/**"],
    rules: {
      "no-restricted-globals": [
        "error",
        { name: "fetch", message: "本机接口统一由 app/api 管理请求和鉴权" },
      ],
    },
  },
  {
    files: ["app/{api,type,constants,utils,lib}/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: [
                "@/layout/**",
                "@/view/**",
                "@/components/**",
                "@/hooks",
                "@/hooks/**",
              ],
              message: "接口、类型和工具不能反向依赖页面或组件",
            },
          ],
        },
      ],
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
