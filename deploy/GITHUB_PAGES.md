# 用 GitHub Pages 做纯静态演示站

这条通道产出的是**只能看、不能写**的演示站：书库、搜索、阅读器翻章、字体/主题切换是真的，
登录/注册/上传/充值/多用户都是本地假后端在演。要真后端请走 [`deploy/DEPLOY.md`](DEPLOY.md)。

---

## 1. 为什么不能直接把 `frontend/dist` 传上去

| 现状 | 直接传 dist 的后果 |
|---|---|
| 前端所有请求打同源 `/api/v1/*`（`frontend/src/api.js`） | Pages 只有静态文件，`/api/v1/auth/session` 404 → 前端认为"没连上服务器"，一直停在登录页 |
| 登录态是 `read_session` Cookie + 服务端 `sessions` 表 | 没有服务端，Cookie 无从校验，书架/进度/主题全空 |
| 路由是 `createWebHistory()` | Pages 没有 SPA 回退：直接访问或刷新 `/read/12`、`/console/history` 一律 404 |
| 书封、头像、原文件下载、源码包都走 Flask 接口 | 只在 `data/` 目录里，静态站拿不到 |

所以演示模式的思路是：**构建时把数据烘进前端，运行时用前端里的假后端接管 `/api/v1`**，
并把路由换成 hash，让整站变成纯静态可访问。

## 2. 演示模式怎么组装的

```
data/reader.db ──(tools/export_demo.py，只读)──▶ frontend/public/demo/*.json（提交进仓库）
                                                         │
frontend/src/demo/data.js  ── 懒加载 meta.json / books/<id>.json
frontend/src/demo/backend.js ── 拦截 window.fetch 的 /api/v1/*，按 reader/routes/*.py 的信封返回
frontend/src/main.js ── VITE_DEMO === "1" 时才 await installDemoBackend() 再挂载
frontend/src/router.js ── 演示构建用 createWebHashHistory()
frontend/vite.config.js ── 演示构建 base "./"，outDir "dist-demo"
```

- **开关只有一个**：`import.meta.env.VITE_DEMO === "1"`。`vite.config.js` 在构建期把它替换成字面量
  `"1"`/`"0"`，所以 `npm run build` 产出的 `frontend/dist` 里**没有**演示代码（`if ("0" === "1")` 被摇掉），
  行为与改造前完全一致：真接口、history 路由、base `/`。
- **产物隔离**：`npm run build` → `frontend/dist`；`npm run build:demo` → `frontend/dist-demo`。
  两者互不覆盖（`build.outDir` + `emptyOutDir`）。
- **响应信封照抄后端**：`{ok:true,data}` / `{ok:false,code,message}`，字段名逐字对齐
  `reader/webkit.py` 的 `book_card` / `public_user` / `theme_payload`，所以 `frontend/src/views/*.vue` 一行没改。
- **写操作落在 localStorage**（键 `reader-demo-state-v1`）：书架、阅读进度、阅读设置、主题解锁/应用、
  自定义主题、书签、划线、打赏、充值都刷新后仍在。想恢复出厂：浏览器控制台
  `localStorage.removeItem("reader-demo-state-v1")` 再刷新。
- **未登录时** `/auth/session` 返回 `{authenticated:false}`；`/auth/login` 任意邮箱 + 任意密码都登入
  导出快照里的演示账号（真实账号是 `test@example.com`，页面底部有"静态演示版"红色横幅常驻提示）。

## 3. 本地构建与自测

```bash
# 1. 导出演示数据（只读 data/reader.db，产物写 frontend/public/demo/）
python tools/export_demo.py
#    → 12 本书 / 177 章 / 2.20 MB，单章正文超过 12000 字符的会截断并附标记
#    可反复重跑（先清空 frontend/public/demo/ 再重建），不写 data/ 下任何文件

# 2. 构建演示包
cd frontend
npm ci            # 或 npm install
npm run build:demo

# 3. 本地静态自测（等价于 Pages 的托管方式）
cd ..
python -m http.server 8799 -d frontend/dist-demo
# 打开 http://127.0.0.1:8799/ → 登录页 → 任意邮箱密码 → 书架 → 开书翻章 → 改字体/主题 → 刷新仍在
```

也可以 `cd frontend && npm run preview:demo`（等价于 `vite preview --mode demo`）。

需要注意的点：

- 演示构建的 `base` 是 `./`，`index.html` 里引用 `./assets/...`。这样仓库挂在
  `https://<user>.github.io/<repo>/` 这种子路径下也能加载资源；**不要**把它改回 `/`。
- 演示站用 hash 路由，地址形如 `https://<user>.github.io/<repo>/#/read/67`。刷新、直接贴链接都不会 404。
- 字体在 `frontend/public/fonts/`（`public/` 会整体拷进产物）：6 个字体合计约 **35 MB**，
  是 `dist-demo` 体积（约 **38 MB**）的主要来源，见第 6 节。

## 4. 部署到 GitHub Pages

1. 把仓库推到 GitHub，默认分支为 `main`（workflow 只监听 `main`，也可以手动 `workflow_dispatch`）。
2. 确认 `frontend/public/demo/` **已提交**（`.gitignore` 里没有它；CI 没有 `data/reader.db`，
   不会替你跑导出脚本）。
3. 仓库 **Settings → Pages → Build and deployment → Source 选 “GitHub Actions”**（不要选 “Deploy from a branch”）。
4. push 到 `main`，`.github/workflows/pages.yml` 会：
   `npm ci` → 校验 `frontend/public/demo/` → `npm run build:demo` → 校验 `dist-demo/index.html` 用相对路径
   → `actions/upload-pages-artifact`（path: `frontend/dist-demo`）→ `actions/deploy-pages`。
5. 首次部署完成后 Pages 页面会给出站点地址，形如 `https://<user>.github.io/<repo>/`。
   国内网络访问 `github.io` 可能很慢，属于网络问题，不是站点坏了。

workflow 需要的权限已经写在文件里：`contents: read`、`pages: write`、`id-token: write`；
`environment: github-pages` 由 `deploy` job 使用。仓库若开了分支保护，记得允许 GitHub Actions 推送 Pages 制品。

## 5. Pages 上哪些功能不可用

| 功能 | 演示站表现 |
|---|---|
| 真注册 / 找回密码 / 改密码 | 不落库。注册直接回"去登录"，找回密码返回一个编出来的临时密码 `Demo1234`，改密码只返回跳转 |
| 上传书籍、传封面 | 返回友好错误："静态演示版不支持上传……要真上传请按 deploy/DEPLOY.md 起后端" |
| 换头像 | 返回友好错误；`/me/avatar` 用的是导出时生成的占位图 |
| 下载原文件（txt/epub）、下载源码包 | 返回友好错误（`data/files`、`deploy/*.zip` 不在静态站里） |
| 充值 / 打赏 / 解锁主题 | 只用 localStorage 里的假余额，会改数字、写假流水，不产生任何真实支付 |
| 搜索 | 只在导出的 12 本书快照里搜，不是全库 100 本 |
| 阅读记录 / 推荐 | 基于快照里的进度和导出书目计算，不是真实全站热度 |
| 多用户 | 只有一个演示账号，所有访问者看到的是同一份快照 + 各自的 localStorage |
| 阅读时长 / 等级 | 心跳只在本地累加，换浏览器即归零 |

演示数据是**快照**：书是公版书库里的 12 本（含 `books.id=67`《杨乃武与小白菜》）、
`books.id=91`《皇黎一统志》这两本本来就有阅读进度的），单章正文截断到 12000 字符并附
「〔静态演示版节选…〕」标记。真实快照里 `test@example.com` 的书架是空的，为了让"我的书籍"首屏不是空白页，
导出时额外写了 `demo_shelf`（8 本）——`meta.json` 里 `user.shelf`（真实，空）和 `user.demo_shelf`
（演示补全）是分开记录的，不混淆。

## 6. 体积与字体注意点

- `frontend/dist-demo` 约 **38 MB**，其中字体约 **35 MB**、演示数据 **2.2 MB**、JS/CSS 约 **0.2 MB**。
  Pages 站点上限远大于此（单站 1 GB），日常构建没问题；但**制品体积**会让每次部署上传慢一些。
- 想瘦身：删 `frontend/public/fonts/` 里用不到的字体（`styles.css` 顶部有 6 个 `@font-face`，
  删字体要同步删对应声明，否则阅读器会显示"该字体文件未安装"）。
  字体不参与 `dist` 与 `dist-demo` 的差异，两种构建都会带。
- 仓库体积：`frontend/public/demo/` 2.2 MB 是可接受的提交量；**不要**把 `frontend/dist-demo/` 提交进仓库
  （根 `.gitignore` 已忽略它，构建产物只由 CI 生成）。
- 演示数据变大时（比如加到 30 本书），导出脚本有 30 MB 预算兜底：超预算会从后往前丢书并打印
  `超出预算丢弃: [...]`，优先保留有阅读进度的书。

## 7. 排障

| 现象 | 检查 |
|---|---|
| 页面一直停在登录页、Console 报 `演示数据缺失（404）` | `frontend/public/demo/meta.json` 没提交，或构建前没跑 `tools/export_demo.py` |
| 资源 404、白屏 | `vite.config.js` 的 `base` 被改回 `/` 了；演示构建必须是 `./` |
| 刷新 `/read/67` 404 | 路由没走 hash（`import.meta.env.VITE_DEMO` 没生效，检查是否用了 `npm run build:demo`） |
| 书架是空的 | localStorage 里存了旧状态：`localStorage.removeItem("reader-demo-state-v1")` 后刷新 |
|  deployments 一直排队 | Settings → Pages 的 Source 不是 GitHub Actions，或仓库没有开启 Pages |

## 8. 要真后端

演示站只是展示用。真实登录、上传、多用户、书币结算、阅读时长统计都在 Flask 后端里，
按 [`deploy/DEPLOY.md`](DEPLOY.md) 部署：裸机（systemd + Nginx + Redis）或 Docker Compose 二选一，
前端用 `npm run build`（默认模式）产出 `frontend/dist` 交给 `python -m reader.serve` 托管。
