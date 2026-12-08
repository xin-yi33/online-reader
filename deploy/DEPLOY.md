# 部署到公网服务器

两种跑法，二选一：

- **A. 裸机**：systemd 守护 Waitress + Nginx 反代 + 本机 redis-server
- **B. Docker Compose**：app + redis + nginx 三个容器一条命令起

共同前置：一台 Linux 服务器（命令按 Ubuntu 22.04/24.04 写），安全组/防火墙放行 80；
有域名后再放 443 并签证书（见每节末尾）。

---

## A. 裸机（systemd + Nginx）

```bash
# 1. 系统依赖
sudo apt update
sudo apt install -y python3-venv python3-pip redis-server nginx

# 2. 部署目录与运行用户
sudo useradd -r -m -d /opt/reader reader
sudo -u reader git clone <仓库地址> /opt/reader    # 或 rsync/scp 上传代码
cd /opt/reader
sudo -u reader python3 -m venv .venv
sudo -u reader .venv/bin/pip install -r requirements.txt

# 3. 前端构建（二选一）
#    a) 本地构建好 frontend/dist 一起上传（推荐，服务器不用装 node）
#    b) 服务器上装 node 后：cd frontend && npm ci && npm run build && cd ..

# 4. Redis：apt 装的默认监听 127.0.0.1:6379，即装即用
sudo systemctl enable --now redis-server
# 可选加固 /etc/redis/redis.conf：maxmemory 64mb + maxmemory-policy allkeys-lru

# 5. 环境变量
sudo -u reader cp deploy/reader.env.example deploy/reader.env   # 按需改

# 6. systemd 守护
sudo cp deploy/reader.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now reader
journalctl -u reader -f          # 看日志确认启动成功

# 7. Nginx 反代
sudo cp deploy/nginx.conf /etc/nginx/conf.d/reader.conf
sudo nginx -t && sudo systemctl reload nginx

# 8. 验证
curl http://127.0.0.1/api/v1/health    # → {"ok":true,"data":{"status":"up"}}
```

**公版书库（可选）**：本地 `data/` 已有数据就直接 rsync 整个 `data/` 上去；
或者把 `公版小说.zip` 放到项目根目录后执行：

```bash
cd /opt/reader
sudo -u reader READER_ENV=production .venv/bin/python -m reader.import_library
```

**升级 HTTPS**：域名解析到服务器后

```bash
sudo apt install -y certbot python3-certbot-nginx
# 把 /etc/nginx/conf.d/reader.conf 里 server_name _ 改成你的域名
sudo certbot --nginx -d your.domain     # 自动改配置并接管续期
```

`READER_ENV=production` 下 Cookie 已强制 `Secure`，无需额外操作。

---

## B. Docker Compose

服务器装好 Docker（`apt install docker.io docker-compose-v2` 或官方脚本）后：

```bash
cd deploy
docker compose up -d --build
curl http://127.0.0.1/api/v1/health
```

- 数据落在 named volume `deploy_reader-data`（db、上传文件、封面、头像）
- 公版书库：`docker cp ../公版小说.zip deploy-app-1:/app/ && docker compose exec app python -m reader.import_library`
- HTTPS：域名就绪后最省事的做法是把 nginx 容器换成 `caddy`（Caddyfile 一行域名即自动签 TLS），或给 nginx 容器挂 certbot 签好的证书目录并补 443 server 段

---

## Redis 在这里做什么

| 用途 | 键前缀 | 说明 |
|---|---|---|
| 接口限流 | `rl:*` | Lua 定窗计数，替代 SQLite 先查再写；被限流量不再写库 |
| 互斥锁 | `lock:*` | 上传配额、主题解锁、充值、打赏的 check-then-act 串行化，请求结束自动释放 |

- `READER_REDIS_URL` 不配置 → 全部回落 SQLite 路径（本地/测试不受影响）
- Redis 故障 → 限流回落 DB、锁放行，可用性优先
- `READER_RATE_LIMIT=off` → 应用完全不计数，只留 Nginx `limit_req`

## 运维速查

```bash
python -m reader.backup            # 备份整库到 data/backups/（compose 里：docker compose exec app python -m reader.backup）
python -m reader.migrate           # 结构迁移（升级代码后跑一次，幂等）
journalctl -u reader -f            # 裸机看日志；compose 是 docker compose logs -f app
```

健康检查 `GET /api/v1/health`；审计事件在 `audit_events` 表。
公网已知边界（演示口、邮箱枚举、时长可刷、SQLite 规模上限）见根目录 README「已知边界」。
