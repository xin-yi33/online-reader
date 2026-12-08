import { createApp } from "vue";
import App from "./App.vue";
import { router } from "./router";
import "./styles.css";

function mount() {
  createApp(App).use(router).mount("#app");
}

if (import.meta.env.VITE_DEMO === "1") {
  // 静态演示构建：先把拦截 /api/v1 的假后端装好，再挂载 Vue，
  // 保证 router 的首个 /auth/session 请求就被接管。
  // 默认构建里这个分支是死代码，动态 import 会被摇掉，dist 不会多出演示包。
  import("./demo/backend.js")
    .then(({ installDemoBackend }) => installDemoBackend())
    .then(mount)
    .catch((error) => {
      console.error(error);
      const host = document.querySelector("#app");
      if (host) {
        host.textContent = "静态演示数据加载失败：请先执行 python tools/export_demo.py 再重新构建。";
      }
    });
} else {
  mount();
}
