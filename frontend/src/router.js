import { createRouter, createWebHistory, createWebHashHistory } from "vue-router";
import { refreshSession, session, setAuthRedirect } from "./api";
import Login from "./views/Login.vue";
import Register from "./views/Register.vue";
import Forgot from "./views/Forgot.vue";
import Shell from "./views/Shell.vue";
import Shelf from "./views/Shelf.vue";
import Recommend from "./views/Recommend.vue";
import Mine from "./views/Mine.vue";
import History from "./views/History.vue";
import Upload from "./views/Upload.vue";
import Downloads from "./views/Downloads.vue";
import Listen from "./views/Listen.vue";
import Account from "./views/Account.vue";
import Password from "./views/Password.vue";
import Settings from "./views/Settings.vue";
import Themes from "./views/Themes.vue";
import Reader from "./views/Reader.vue";
import NotFound from "./views/NotFound.vue";

// GitHub Pages 没有 SPA 回退：静态托管上刷新 /read/12 会 404，
// 所以演示构建改用 hash 路由（/#/read/12）；真后端仍然是 history 路由。
const DEMO = import.meta.env.VITE_DEMO === "1";

export const router = createRouter({
  history: DEMO ? createWebHashHistory() : createWebHistory(),
  routes: [
    { path: "/", redirect: "/console" },
    { path: "/login", component: Login },
    { path: "/register", component: Register },
    { path: "/forgot-password", component: Forgot },
    {
      path: "/console",
      component: Shell,
      children: [
        { path: "", component: Shelf },
        { path: "recommend", component: Recommend },
        { path: "uploads", component: Mine },
        { path: "history", component: History },
        { path: "upload", component: Upload },
        { path: "downloads", component: Downloads },
      ],
    },
    { path: "/listen", component: Shell, children: [{ path: "", component: Listen }] },
    { path: "/account", component: Shell, children: [{ path: "", component: Account }] },
    { path: "/account/password", component: Password },
    { path: "/settings", component: Shell, children: [{ path: "", component: Settings }] },
    { path: "/settings/themes", component: Shell, children: [{ path: "", component: Themes }] },
    { path: "/read/:bookId", component: Reader },
    { path: "/:pathMatch(.*)*", component: NotFound },
  ],
});

setAuthRedirect(() => {
  const current = router.currentRoute.value;
  if (current.path === "/login") return;
  router.push({ path: "/login", query: current.fullPath === "/" ? {} : { next: current.fullPath } });
});

const openPaths = new Set(["/login", "/register", "/forgot-password"]);

router.beforeEach(async (to) => {
  if (!session.ready) {
    try { await refreshSession(); } catch { /* 未连上服务器时先进入登录页 */ }
  }
  if (!session.authenticated) {
    if (openPaths.has(to.path)) return true;
    return { path: "/login", query: { next: to.fullPath } };
  }
  if (session.user?.must_change_password && to.path !== "/account/password") return "/account/password";
  if (openPaths.has(to.path)) return session.redirect || "/console";
  return true;
});
