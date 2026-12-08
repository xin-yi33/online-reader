# 在线阅读系统

Flask + SQLite 后端，Vue 3 + Vite 前端的中文在线阅读站。自带公版书库、上传/听书/笔记/主题/书币。

## 一键启动（本机，Windows）

双击项目里的 **`启动在线阅读系统`**（或 `一键启动.bat`）：自动检查依赖 → 按需构建前端 → 后台起 Waitress → 等健康检查通过 → 打开浏览器。
停止用 `停止服务.bat`，改了后端用 `重启服务.bat`，`重启服务.bat --rebuild` 强制重打包前端。细节见 `启动说明.md`。

## 托管方式

- **真站**：后端是 Flask + SQLite，必须跑 Python 进程；按 `deploy/DEPLOY.md` 部署（systemd + Nginx 或 docker compose），前端 `npm run build` 后由后端同源托管。
- **GitHub Pages**：只能托管静态文件，直接放 `frontend/dist` 会卡在登录页。仓库带了「纯静态演示模式」（`npm run build:demo`）：数据烘进前端、假后端接管 `/api/v1`、hash 路由，`github.io` 上能浏览书库/搜索/翻章/换主题，但注册、上传、充值是本地演示。步骤见 `deploy/GITHUB_PAGES.md`。

## 开发

```bash
pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
python server.py          # 开发：Flask 自带服务器，127.0.0.1:8765
python -m pytest tests/   # 后端测试（接口主路径 + 安全边界）
```

## 生产部署

```bash
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
READER_ENV=production READER_BEHIND_PROXY=1 \
  python -m reader.serve          # Waitress，默认 127.0.0.1:8765
```

公网应放在 Nginx 之后：Nginx 终结 TLS、做网关级限流并转发 `X-Forwarded-For/Proto`。
`READER_ENV=production` 下默认：找回密码接口关闭、演示充值接口关闭、Cookie 强制 `Secure`、
应用内限流仍可开（`READER_RATE_LIMIT=off` 时完全交给网关）。

完整部署步骤（裸机 systemd+Nginx 或 docker compose）、站点配置与运行单元在
`deploy/` 下，见 `deploy/DEPLOY.md`。配置 `READER_REDIS_URL` 后限流计数与
关键段互斥锁走 Redis；不配则回落 SQLite，行为不变。

### 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `READER_ENV` | development | `production` 收紧以下默认值 |
| `READER_BEHIND_PROXY` | 0 | 可信反代层数，>0 启用 ProxyFix |
| `READER_SECURE_COOKIES` | auto | 1/0；production 默认 1 |
| `READER_RATE_LIMIT` | auto | `auto` 有 Redis 用 Redis 否则 SQLite；`db` 强制 SQLite；`off` 应用不计数，限流交给网关 |
| `READER_REDIS_URL` | 空 | 如 `redis://127.0.0.1:6379/0`；启用限流计数与上传/解锁/充值/打赏互斥锁 |
| `READER_PASSWORD_RESET` | auto | `demo` 回显临时密码；production 默认 `disabled` |
| `READER_RECHARGE` | auto | 演示充值；production 默认 `off` |
| `READER_QUOTA_BYTES` | 200MB | 单用户上传总量上限 |
| `READER_QUOTA_BOOKS` | 100 | 单用户上传本数上限 |
| `READER_DATA_DIR` / `READER_SQLITE_PATH` / `READER_SOURCE_ZIP` | data/ 内 | 数据目录可搬走 |
| `READER_HOST` / `READER_PORT` / `READER_THREADS` | 127.0.0.1 / 8765 / 8 | Waitress 监听 |

## 数据维护

```bash
python -m reader.migrate               # 幂等结构迁移（新表/索引/版本戳）
python -m reader.migrate --rebuild-fk  # 旧表重建为带外键（自动先备份）
python -m reader.migrate --split-long  # 切分超长章节（自动先备份）
python -m reader.migrate --clean-wiki  # 清理存量正文的维基标记（自动先备份）
python -m reader.backup                # data/backups/ 下生成整库 zip
```

健康检查：`GET /api/v1/health`。审计事件写 `audit_events` 表（登录、注册、上传、删除、重置、改密、充值），不记录口令与验证码答案。

## 已知边界（审计划痕）

- 找回密码是"验证码+邮箱→回显临时密码"的演示设计，无邮件通道；production 必须关闭（默认已关），对外部署要接真正的验证通道。
- 充值是无校验演示口；production 默认关闭。要真收款需接支付回调验签。
- 登录/注册接口区分"邮箱不存在/密码错误"，可被用来枚举注册邮箱——文档设计如此，公网版建议合并文案。
- 阅读时长由客户端自报（60s/25s 窗口封顶），段位可按约 2.4 倍刷，勿把段位挂钩权益。
- 数据库是 **SQLite 单文件**。需求文档里的 MySQL 支持已撤回：SQLite 的 WAL + 单写多读足够支撑当前规模；若日后迁 MySQL，需把 `reader/db.py` 的连接层换掉并迁移 `ON DELETE`/`AUTOINCREMENT` 方言。

## 结构

```
reader/
  web.py        装配层：中间件、启动建表、错误处理
  webkit.py     响应信封 / 会话·CSRF / 限流 / 审计 / 书籍助手
  routes/       auth · library · reading · misc 四组路由
  books.py      txt/epub 解析、解压与图片上限、封面重编码、维基清理、长章切分
  db.py         SQLite 连接、DDL（外键+索引）、schema 版本
  migrate.py    结构迁移与存量数据清洗（自动先备份）
  backup.py     整库备份到 data/backups/
  serve.py      Waitress 生产入口
  config.py     READER_* 环境变量
  redis_client.py 可选 Redis：Lua 定窗限流 + 请求级互斥锁（不配 READER_REDIS_URL 则回落 SQLite）
frontend/       Vue 3 + Vite
tests/          pytest：接口主路径 + 安全边界 + Redis 路径（假客户端）
deploy/         Dockerfile · docker-compose · nginx 双配置 · systemd unit · DEPLOY.md
```
