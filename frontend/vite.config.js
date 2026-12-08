import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// 两种构建：
//   npm run build       → 真接口、history 路由、base "/"，产物 frontend/dist（行为与以前完全一致）
//   npm run build:demo  → VITE_DEMO=1、hash 路由、base "./"，产物 frontend/dist-demo（GitHub Pages）
//
// 演示模式只由 import.meta.env.VITE_DEMO === "1" 触发；这里把该常量在构建时替换成字面量
// "1" / "0"，默认构建里演示分支就是 if ("0" === "1")，会被摇掉，dist 不含演示代码。
export default defineConfig(({ mode }) => {
  const demo = mode === "demo" || process.env.VITE_DEMO === "1";
  return {
    plugins: [vue()],
    base: demo ? "./" : "/",
    define: {
      "import.meta.env.VITE_DEMO": JSON.stringify(demo ? "1" : "0"),
    },
    build: {
      outDir: demo ? "dist-demo" : "dist",
      emptyOutDir: true,
    },
    server: {
      proxy: {
        "/api": "http://127.0.0.1:8765",
      },
    },
  };
});
