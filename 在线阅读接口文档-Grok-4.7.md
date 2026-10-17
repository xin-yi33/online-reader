# 在线阅读系统接口文档

| 项 | 内容 |
| --- | --- |
| 文档状态 | 可据此实现 |
| 版本 | 1.0 |
| 日期 | 2026-10-13 |
| 作者模型 | Grok-4.7 |
| 配套需求 | 《在线阅读需求文档（详细版）-Grok-4.7.md》 |
| 基址 | `/api/v1` |

行为、文案、排序和裁决以需求文档为准。本文固定路径、方法、字段和状态码。需求编号沿用需求文档中的 `FR-*`。

---

## 1. 约定

### 1.1 协议

- 编码 UTF-8。JSON 接口的 `Content-Type` 为 `application/json; charset=utf-8`。
- 时间字段使用 UTC，格式 `YYYY-MM-DDTHH:mm:ssZ`。
- 标识字段是十进制整数。`captcha_id` 是 32 个小写十六进制字符。
- 分页从 1 开始。书架、推荐、查找、主题馆忽略客户端传入的 `page_size`，固定每页 20 条。其他列表也固定 20 条。
- 写请求使用 `POST`、`PATCH`、`PUT`、`DELETE`。除 `GET /captcha` 外，写请求必须带 `X-CSRF-Token`。
- 需要登录的接口没有有效会话时，返回 401，`code` 为 `UNAUTHORIZED`。

### 1.2 会话与 CSRF

| Cookie | 可读脚本 | 说明 |
| --- | --- | --- |
| `read_session` | 否 | 登录后签发，HttpOnly，SameSite=Lax，Path=/，Max-Age=604800。HTTPS 时加 Secure |
| `read_csrf` | 是 | 获取验证码时若尚无此 Cookie 则签发。写请求的 `X-CSRF-Token` 必须与它相等 |

CSRF 不符返回 403：

```json
{ "ok": false, "code": "CSRF_MISMATCH", "message": "页面已过期，请刷新后重试" }
```

这条文案只用于 CSRF，不放进需求文档的业务文案表。

### 1.3 响应信封

成功：

```json
{ "ok": true, "data": {} }
```

失败：

```json
{ "ok": false, "code": "PASSWORD_WRONG", "message": "密码错误" }
```

`message` 与需求文档第 7.4 节一致的，必须逐字相同。业务校验失败使用 HTTP 400。身份失败使用 401。已登录但无权使用 403。资源不存在使用 404。超出限流或锁定使用 429。文件过大使用 413。服务器未预期错误使用 500，`code` 为 `INTERNAL`，`message` 为「服务暂时不可用」。500 的正文不包含堆栈、SQL 或路径。

### 1.4 公共对象

用户公开对象不包含哈希、验证码和临时密码：

```json
{
  "id": 1,
  "email": "reader@example.com",
  "username": "读者",
  "avatar_url": "/api/v1/me/avatar",
  "created_at": "2026-10-13T02:30:00Z",
  "reading_seconds": 3600,
  "rank": { "code": "scholar", "name": "书生" },
  "reading_label": "书生 · 已阅读 1 小时 0 分",
  "coin_balance": 60,
  "must_change_password": false
}
```

书籍卡片：

```json
{
  "id": 12,
  "title": "山海",
  "author": "佚名",
  "cover_url": "/api/v1/books/12/cover",
  "has_cover_image": false,
  "visibility": "public",
  "format": "txt",
  "tags": ["志怪"],
  "word_count": 20000,
  "chapter_count": 2,
  "last_read_at": "2026-10-13T03:00:00Z",
  "favorited": true,
  "progress_ratio": 0.42
}
```

`has_cover_image` 为 false 时，前端仍请求 `cover_url` 得到灰色底图，并把书名叠上去。灰色底图本身不含书名像素。

分页：

```json
{ "page": 1, "page_size": 20, "total": 45, "page_count": 3 }
```

### 1.5 错误码与 HTTP 状态

| code | HTTP | message |
| --- | --- | --- |
| EMAIL_INVALID | 400 | 邮箱格式不正确 |
| EMAIL_NOT_FOUND | 400 | 邮箱不存在 |
| EMAIL_EXISTS | 400 | 邮箱已存在 |
| PASSWORD_WRONG | 400 | 密码错误 |
| PASSWORD_WEAK | 400 | 密码必须包含字母和数字，且不少于8位 |
| PASSWORD_MISMATCH | 400 | 两次密码不一致 |
| CAPTCHA_WRONG | 400 | 验证码错误 |
| CAPTCHA_EXPIRED | 400 | 验证码已过期 |
| USERNAME_INVALID | 400 | 用户名需为1到10个字符 |
| QUERY_REQUIRED | 400 | 请输入要查找的书名或作者 |
| FILE_TYPE | 400 | 仅支持 txt 和 epub |
| ENCODING | 400 | 无法识别文本编码，请使用 UTF-8 或 GBK |
| RIGHTS_REQUIRED | 400 | 请确认拥有该文件的合法使用权 |
| THEME_LOCKED | 400 | 主题尚未解锁 |
| COIN_INSUFFICIENT | 400 | 书币不足 |
| VALIDATION | 400 | 由具体接口给出固定中文 message |
| UNAUTHORIZED | 401 | 请先登录 |
| CSRF_MISMATCH | 403 | 页面已过期，请刷新后重试 |
| FORBIDDEN | 403 | 没有这笔操作的权限 |
| BOOK_NOT_FOUND | 404 | 找不到这本书 |
| NOT_FOUND | 404 | 找不到对应内容 |
| FILE_TOO_LARGE | 413 | 文件超过20MB |
| ACCOUNT_LOCKED | 429 | 尝试次数过多，请15分钟后再试 |
| RATE_LIMITED | 429 | 操作过于频繁，请稍后再试 |
| SOURCE_MISSING | 404 | 源码包尚未放置到服务器 |

封面文件过大时，`message` 仍用「文件超过20MB」不符合事实。封面超过 2MB 时使用 413，`code` 为 `FILE_TOO_LARGE`，`message` 为「封面超过2MB」。头像超过 1MB 时 message 为「头像超过1MB」。这两句只在对应接口使用。

---

## 2. 接口一览

| 方法 | 路径 | 登录 | 需求 |
| --- | --- | --- | --- |
| GET | `/captcha` | 否 | FR-AUTH-08、D-CAPTCHA |
| POST | `/auth/register` | 否 | FR-AUTH-01 至 FR-AUTH-06 |
| POST | `/auth/login` | 否 | FR-AUTH-10、FR-AUTH-11 |
| POST | `/auth/logout` | 是 | FR-AUTH-19 |
| GET | `/auth/session` | 否 | FR-AUTH-12 |
| POST | `/auth/password/reset` | 否 | FR-AUTH-14、FR-AUTH-15 |
| POST | `/auth/password/change` | 是 | FR-AUTH-18 |
| GET | `/me` | 是 | FR-ACCT-01 |
| PATCH | `/me` | 是 | FR-ACCT-02 |
| POST | `/me/avatar` | 是 | FR-ACCT-02 |
| GET | `/me/avatar` | 是 | FR-ACCT-03 |
| GET | `/me/settings` | 是 | FR-SET-01 |
| PUT | `/me/settings` | 是 | FR-SET-01 |
| GET | `/shelf` | 是 | FR-SHELF-01 至 FR-SHELF-03 |
| POST | `/shelf/{book_id}` | 是 | FR-SHELF-07 |
| DELETE | `/shelf/{book_id}` | 是 | FR-SHELF-07 |
| GET | `/history` | 是 | D-SHELF |
| GET | `/books/search` | 是 | FR-SEARCH-01 至 FR-SEARCH-03 |
| GET | `/books/recommend` | 是 | FR-RECO-01 至 FR-RECO-04 |
| GET | `/books/mine` | 是 | FR-BOOK-10 |
| GET | `/downloads` | 是 | FR-BOOK-08 |
| POST | `/books` | 是 | FR-BOOK-01 至 FR-BOOK-06 |
| GET | `/books/{book_id}` | 是 | FR-BOOK-07 |
| DELETE | `/books/{book_id}` | 是 | FR-BOOK-09 |
| GET | `/books/{book_id}/chapters` | 是 | FR-BOOK-04 |
| GET | `/books/{book_id}/chapters/{chapter_id}` | 是 | FR-BOOK-05、FR-READ-06 |
| GET | `/books/{book_id}/cover` | 是 | FR-SHELF-04 |
| GET | `/books/{book_id}/download` | 是 | FR-BOOK-08 |
| GET | `/progress/{book_id}` | 是 | FR-READ-06 |
| PUT | `/progress/{book_id}` | 是 | FR-READ-05、FR-READ-06 |
| POST | `/reading/heartbeat` | 是 | FR-STATS-01 |
| GET | `/books/{book_id}/bookmarks` | 是 | FR-READ-07 |
| POST | `/books/{book_id}/bookmarks` | 是 | FR-READ-07 |
| DELETE | `/bookmarks/{bookmark_id}` | 是 | FR-READ-07 |
| GET | `/books/{book_id}/highlights` | 是 | FR-READ-08 |
| POST | `/books/{book_id}/highlights` | 是 | FR-READ-08 |
| DELETE | `/highlights/{highlight_id}` | 是 | FR-READ-08 |
| GET | `/themes` | 是 | FR-SET-02 |
| POST | `/themes` | 是 | FR-SET-03 |
| POST | `/themes/{theme_id}/apply` | 是 | FR-SET-02 |
| POST | `/themes/{theme_id}/unlock` | 是 | FR-PAY-05 |
| DELETE | `/themes/{theme_id}` | 是 | FR-SET-03 |
| GET | `/wallet` | 是 | FR-PAY-01 |
| GET | `/wallet/packages` | 是 | FR-PAY-02 |
| POST | `/wallet/recharge` | 是 | FR-PAY-02、FR-PAY-03 |
| GET | `/wallet/ledger` | 是 | FR-PAY-03 |
| POST | `/books/{book_id}/tip` | 是 | FR-PAY-06 |
| GET | `/meta/fonts` | 是 | FR-READ-03 |
| GET | `/meta/ranks` | 是 | FR-STATS-02 |
| GET | `/system/source` | 是 | FR-SET-04 |

下面每节的「失败」只列该接口特有或容易判错的情况。通用 401、403 CSRF、500 不再重复。

---

## 3. 验证码与账号

### 3.1 获取验证码

`GET /api/v1/captcha?purpose=login`

`purpose` 只允许 `login` 或 `reset`。缺省或别的值返回 400 `VALIDATION`，message 为「验证码用途不正确」。

成功 200：

```json
{
  "ok": true,
  "data": {
    "captcha_id": "0123456789abcdef0123456789abcdef",
    "question": "37 + 18 = ?",
    "expires_in_seconds": 120
  }
}
```

响应体、响应头和两个 Cookie 都不得含答案。同一 IP 每分钟超过 10 次返回 429 `RATE_LIMITED`。旧题在过期前仍然有效，直到被校验核销。前端换一题只是再请求一次，不单独作废旧题；旧题若未使用，在有效期内仍可通过接口提交。界面上的「换一题」因此必须丢弃旧 `captcha_id`，只提交最后一次拿到的题。

对应：D-CAPTCHA、SC-25。

### 3.2 注册

`POST /api/v1/auth/register`

```json
{
  "username": "读者",
  "email": "Reader@Example.com",
  "password": "Read1234",
  "confirm_password": "Read1234"
}
```

服务端把邮箱规范成小写后，按需求 FR-AUTH-04 的顺序检查。成功 201，不签发 `read_session`：

```json
{
  "ok": true,
  "data": {
    "redirect": "/login"
  }
}
```

失败时只返回最先发现的那一条。同一 IP 每小时超过 5 次成功或失败的注册请求，返回 429 `RATE_LIMITED`。计数包含被拒绝的请求，避免用错误口令探测。

### 3.3 登录

`POST /api/v1/auth/login`

```json
{
  "email": "reader@example.com",
  "password": "Read1234",
  "captcha_id": "0123456789abcdef0123456789abcdef",
  "captcha_answer": "55"
}
```

处理顺序与 D-LOGIN-ORDER 一致：

1. 核销验证码。过期为 `CAPTCHA_EXPIRED`，其余失败为 `CAPTCHA_WRONG`。此步失败不查询邮箱、锁定或口令。
2. 规范化邮箱。不存在则做哑哈希校验后返回 `EMAIL_NOT_FOUND`。
3. 若该邮箱处于锁定期，返回 429 `ACCOUNT_LOCKED`。
4. 校验口令。失败则记一次失败。这次失败使 15 分钟内的失败次数达到 5 时，返回 `ACCOUNT_LOCKED`；未达到时返回 `PASSWORD_WRONG`。
5. 成功则清零失败次数，更换会话标识，写 `read_session`。

成功 200：

```json
{
  "ok": true,
  "data": {
    "user": {},
    "redirect": "/console"
  }
}
```

`user` 为公共对象。`must_change_password` 为真时 `redirect` 为 `/account/password`。

`captcha_answer` 去掉首尾空白后必须是十进制整数的规范写法，不允许正号、小数和全角数字。否则在核销时按验证码错误处理。

### 3.4 当前会话

`GET /api/v1/auth/session`

未登录 200：

```json
{ "ok": true, "data": { "authenticated": false } }
```

已登录 200 时 `authenticated` 为 true，并带 `user` 与 `redirect`。`redirect` 规则与登录成功相同。这个接口不刷新会话有效期。

### 3.5 退出

`POST /api/v1/auth/logout`

成功 200，`data` 为 `{ "redirect": "/login" }`。服务端会话删除，响应清除 `read_session`。

### 3.6 找回并签发临时密码

`POST /api/v1/auth/password/reset`

```json
{
  "email": "reader@example.com",
  "captcha_id": "0123456789abcdef0123456789abcdef",
  "captcha_answer": "49"
}
```

顺序：同一邮箱一小时内已成功签发 5 次则 429 `RATE_LIMITED`；再核销 `purpose=reset` 的验证码；再查邮箱。验证码失败不透露邮箱是否存在。

成功 200：

```json
{
  "ok": true,
  "data": {
    "temporary_password": "a8K3m2pQ7x",
    "expires_in_seconds": 1800,
    "must_change_password": true,
    "notice": "这是一次性临时密码，不是原密码。关闭后不能再次查看。"
  }
}
```

`temporary_password` 只出现在这一次成功响应中。不写日志。再次调用会生成另一串临时密码并作废上一串。临时密码满足密码组成规则，字符集不含 `0`、`O`、`1`、`l`、`I`。

### 3.7 修改密码

`POST /api/v1/auth/password/change`

```json
{
  "current_password": "a8K3m2pQ7x",
  "password": "Read5678",
  "confirm_password": "Read5678"
}
```

当前口令不对返回 `PASSWORD_WRONG`。新密码组成不合法返回 `PASSWORD_WEAK`。确认密码不合法同样返回 `PASSWORD_WEAK`。两者合法但不一致返回 `PASSWORD_MISMATCH`。临时密码过期时，当前口令按错误处理。

成功 200：清除强制改密和过期时间，其他会话失效，当前会话保留。

```json
{ "ok": true, "data": { "redirect": "/console" } }
```

用户处于强制改密时，除本节、`GET /auth/session`、`GET /me`、`POST /auth/logout`、`GET /captcha` 以外的业务接口返回 403：

```json
{
  "ok": false,
  "code": "PASSWORD_CHANGE_REQUIRED",
  "message": "请先修改临时密码"
}
```

---

## 4. 资料与设置

### 4.1 我的资料

`GET /api/v1/me` 返回用户公共对象。

`PATCH /api/v1/me`

```json
{ "username": "新名字" }
```

只接受 `username`。多出来的字段忽略。校验失败为 `USERNAME_INVALID`。成功返回更新后的用户对象。邮箱和加入时间没有写入入口。

### 4.2 头像

`POST /api/v1/me/avatar`，`multipart/form-data`，字段名 `file`。

允许 png、jpeg、webp，最大 1MB。成功后居中裁成 256×256 png，替换旧文件。200 返回用户对象，`avatar_url` 加查询参数 `v` 为新的更新时间戳，便于刷新缓存。

`GET /api/v1/me/avatar` 返回 `image/png`。没有上传过头像时返回产品自带的默认灰图，不是 JSON。未登录 401，正文仍用错误信封。

### 4.3 设置

`GET /api/v1/me/settings` 返回需求文档 9.2 的对象，并额外带上当前主题摘要：

```json
{
  "ok": true,
  "data": {
    "font_family": "noto-serif-sc",
    "font_size_px": 18,
    "line_height": 1.8,
    "brightness": 100,
    "content_width_px": 800,
    "page_mode": "scroll",
    "theme_id": 1,
    "theme": {
      "id": 1,
      "code": "light",
      "name": "浅色",
      "background": "#F7F3E8",
      "text_color": "#2B2B2B"
    }
  }
}
```

`PUT /api/v1/me/settings` 提交除 `theme` 外的七个键。缺键、枚举不在需求允许值、主题未解锁或主题不存在，均 400 `VALIDATION`，message 为「设置值不正确」，整份不保存。应用主题走解锁/应用接口，不在这里绕过价格。

---

## 5. 书架、记录、查找、推荐

### 5.1 我的书籍

`GET /api/v1/shelf?page=1`

只返回收藏。排序见 FR-SHELF-02。

```json
{
  "ok": true,
  "data": {
    "items": [],
    "pagination": { "page": 1, "page_size": 20, "total": 0, "page_count": 0 }
  }
}
```

`page` 小于 1 按 1。大于总页数时 `items` 为空，`pagination` 仍给出真实总数。空收藏不是错误，前端据此显示空状态文案。

### 5.2 收藏与取消

`POST /api/v1/shelf/{book_id}`

`DELETE /api/v1/shelf/{book_id}`

对已是该状态的请求返回 200，不报冲突。看不到的书返回 404 `BOOK_NOT_FOUND`。成功：

```json
{ "ok": true, "data": { "book_id": 12, "favorited": true } }
```

取消时 `favorited` 为 false。进度行保留。

### 5.3 阅读记录

`GET /api/v1/history?page=1`

返回当前用户有进度的书，按 `last_read_at` 降序，id 降序。未收藏的书也在其中，`favorited` 标明状态。卡片结构同书籍卡片。

### 5.4 查找

`GET /api/v1/books/search?q=山海&page=1`

`q` 去掉空白后为空，400 `QUERY_REQUIRED`。长度超过 50，400 `VALIDATION`，message 为「查找词过长」。

没有命中时仍是 200：

```json
{
  "ok": true,
  "data": {
    "items": [],
    "message": "查找不到",
    "pagination": { "page": 1, "page_size": 20, "total": 0, "page_count": 0 }
  }
}
```

有命中时 `message` 为空字符串。匹配、范围和排序见 FR-SEARCH-01 至 FR-SEARCH-03。

### 5.5 推荐

`GET /api/v1/books/recommend?page=1`

卡片在书籍卡片上增加：

```json
{
  "score": 0.73,
  "reason": "与你读过的作者相同"
}
```

`score` 保留两位小数。算法、排除规则和理由只允许需求文档中的三句加冷启动那句。分页在排序完成之后截取。

### 5.6 我上传的与可下载列表

`GET /api/v1/books/mine?page=1` 只含当前用户上传的书，上传时间降序。

`GET /api/v1/downloads?page=1` 含自己上传的、公开的、自己收藏的，按最近阅读时间降序，没有阅读时间的按书名升序排在后面。每项增加 `file_size` 和 `download_url`。`download_url` 为 `/api/v1/books/{id}/download`。

---

## 6. 书籍与阅读

### 6.1 上传

`POST /api/v1/books`，`multipart/form-data`。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| file | 是 | txt 或 epub，最大 20MB |
| title | 否 | 缺省取文件名，最长 80 个码位 |
| author | 否 | 缺省「佚名」，最长 40 个码位 |
| tags | 否 | 逗号或换行分隔，最多 8 个，每个最长 10 个码位 |
| visibility | 否 | `public` 或 `private`，缺省 `public` |
| cover | 否 | png、jpeg、webp，最大 2MB |
| rights_confirmed | 是 | 必须是字符串 `true` |

`rights_confirmed` 不是 `true` 时 400 `RIGHTS_REQUIRED`，不落文件。类型或大小错误时删除本次临时文件。解析失败时同样不留书籍行。

成功 201：

```json
{
  "ok": true,
  "data": {
    "book": {},
    "chapters": [
      { "id": 1, "index": 1, "title": "第一章", "word_count": 1000 }
    ]
  }
}
```

这里的 `book` 是书籍卡片。章节列表不含正文。

### 6.2 详情与删除

`GET /api/v1/books/{book_id}`

在卡片字段外增加 `description`（本期可为空字符串）、`heat`、`read_user_count`、`owner_is_me`。无权阅读按不存在处理，404 `BOOK_NOT_FOUND`。

`DELETE /api/v1/books/{book_id}` 仅上传者可调用。成功 200，`data` 为 `{ "deleted": true }`。其他人 403 `FORBIDDEN`。不存在或无权知晓的私有书返回 404，避免用 403 探明私有书是否存在。上传者删除自己的私有书返回 200。

### 6.3 章节

`GET /api/v1/books/{book_id}/chapters`

```json
{
  "ok": true,
  "data": {
    "items": [
      { "id": 1, "index": 1, "title": "第一章", "word_count": 1000 }
    ]
  }
}
```

`GET /api/v1/books/{book_id}/chapters/{chapter_id}`

```json
{
  "ok": true,
  "data": {
    "id": 2,
    "book_id": 12,
    "index": 2,
    "title": "第二章",
    "content": "第一段\n\n第二段",
    "word_count": 800,
    "prev_chapter_id": 1,
    "next_chapter_id": null
  }
}
```

`content` 是纯文本。章节不属于该书、或书不可见，都返回 404 `NOT_FOUND`，message 为「找不到对应内容」。读取本章不自动写进度；进入阅读位置由进度接口负责，这样目录预取不会改排序。

### 6.4 封面与下载

`GET /api/v1/books/{book_id}/cover` 返回 `image/png` 或上传封面的实际类型。无上传封面时返回 600×800、`#8B8B8B` 的 png，图片内不绘制书名。看不到这本书时返回 404 `BOOK_NOT_FOUND`，不返回灰色底图。

`GET /api/v1/books/{book_id}/download` 返回原文件。`Content-Disposition` 为附件，文件名是书名加 `.txt` 或 `.epub`。书名中的引号和控制字符替换为下划线。不可见的书 404。

### 6.5 进度

`GET /api/v1/progress/{book_id}`

尚无进度时 200，`data` 为：

```json
{
  "book_id": 12,
  "chapter_id": null,
  "offset": 0,
  "progress_ratio": 0,
  "last_read_at": null
}
```

`PUT /api/v1/progress/{book_id}`

```json
{ "chapter_id": 2, "offset": 120 }
```

服务端检查章节属于该书，偏移在 `0` 到该章码位长度之间。不合法返回 400 `VALIDATION`，message 为「阅读位置不正确」。服务端重算 `progress_ratio`，更新 `last_read_at`。若这是该用户该书第一条进度，书籍 `read_user_count` 加 1。

成功返回保存后的进度对象。这个接口不改变收藏。

### 6.6 心跳

`POST /api/v1/reading/heartbeat`

```json
{
  "book_id": 12,
  "chapter_id": 2,
  "visible": true,
  "focused": true,
  "active_within_60s": true,
  "client_delta_seconds": 30
}
```

成功始终 200。计入条件见 FR-STATS-01。不计入时：

```json
{
  "ok": true,
  "data": {
    "counted_seconds": 0,
    "reading_seconds": 3600,
    "rank": { "code": "scholar", "name": "书生" },
    "reading_label": "书生 · 已阅读 1 小时 0 分"
  }
}
```

计入时 `counted_seconds` 为实际加上的 1 到 60 秒。书不可见返回 404。心跳不代替进度保存。

### 6.7 书签

`GET /api/v1/books/{book_id}/bookmarks` 按创建时间升序返回当前用户的书签。

`POST /api/v1/books/{book_id}/bookmarks`

```json
{ "chapter_id": 2, "offset": 120 }
```

同一用户、书、章、偏移已存在时 200 返回原书签，不新建。成功新建为 201。

```json
{
  "ok": true,
  "data": {
    "id": 9,
    "book_id": 12,
    "chapter_id": 2,
    "offset": 120,
    "created_at": "2026-10-13T03:10:00Z"
  }
}
```

`DELETE /api/v1/bookmarks/{bookmark_id}` 只能删除自己的。成功 `{ "deleted": true }`。别人的或不存在的返回 404 `NOT_FOUND`。

### 6.8 划线

`GET /api/v1/books/{book_id}/highlights`

`POST /api/v1/books/{book_id}/highlights`

```json
{
  "chapter_id": 2,
  "start_offset": 10,
  "end_offset": 24,
  "note": "这一句要再看"
}
```

`note` 可缺省，按空字符串保存，最长 200 个码位。起点必须小于终点，且区间落在正文内。否则 400 `VALIDATION`，message 为「划线位置不正确」。笔记超长 message 为「笔记过长」。成功 201 返回含 `id` 的划线对象。颜色不接收客户端参数。

`DELETE /api/v1/highlights/{highlight_id}` 与书签删除的权限相同。

---

## 7. 主题、钱包与元数据

### 7.1 主题列表

`GET /api/v1/themes?page=1`

预设 20 个在前，当前用户的自定义主题在后。每页 20 条。

```json
{
  "id": 3,
  "code": "wood",
  "name": "木质黄",
  "kind": "preset",
  "background": "#E7D3A1",
  "text_color": "#3F2E16",
  "font_family": "noto-serif-sc",
  "price_coins": 0,
  "unlocked": true,
  "applied": false,
  "preview_text": "永夜有光"
}
```

### 7.2 创建、应用、解锁、删除

`POST /api/v1/themes`

```json
{
  "name": "我的夜读",
  "background": "#1B2420",
  "text_color": "#E7F0E4",
  "font_family": "lxgw-wenkai"
}
```

名称、颜色和字体不合法时 400 `VALIDATION`，message 为「主题格式不正确」。已有 5 个自定义主题时 message 为「自定义主题最多5个」。成功 201 返回主题对象，`unlocked` 为 true，`price_coins` 为 0。创建不自动应用。

`POST /api/v1/themes/{theme_id}/apply`

未解锁返回 400 `THEME_LOCKED`，不改当前主题。已解锁则写入设置里的 `theme_id`，200 返回该主题对象，`applied` 为 true。

`POST /api/v1/themes/{theme_id}/unlock`

价格为 0 或已经解锁时不扣费，行为与应用相同。价格大于余额时 400 `COIN_INSUFFICIENT`，余额和主题都不变。足够时扣费、写 `reason=unlock` 的流水、写入解锁、并应用。200：

```json
{
  "ok": true,
  "data": {
    "theme_id": 19,
    "coin_balance": 40,
    "applied": true
  }
}
```

`DELETE /api/v1/themes/{theme_id}` 只能删除自己的自定义主题。预设主题返回 403 `FORBIDDEN`。若删除的是当前主题，设置回退到 id 为 1 的浅色。成功 `{ "deleted": true, "theme_id": 1 }`，其中 `theme_id` 是删除后的当前主题。

### 7.3 钱包

`GET /api/v1/wallet`

```json
{
  "ok": true,
  "data": {
    "coin_balance": 60,
    "demo_notice": "演示充值，不会产生真实支付"
  }
}
```

`GET /api/v1/wallet/packages` 返回需求文档表格中的 6 个套餐，顺序不变：

```json
{
  "code": "p30",
  "name": "入门书库",
  "price_label": "30",
  "coins": 300,
  "bonus_label": "含加赠 30"
}
```

`price_label` 只供展示。服务端入账使用套餐表中的 `coins`，不信任客户端传来的数字。

`POST /api/v1/wallet/recharge`

```json
{ "package_code": "p30" }
```

未知编码 400 `VALIDATION`，message 为「没有这个演示套餐」。成功 200：

```json
{
  "ok": true,
  "data": {
    "package_code": "p30",
    "credited_coins": 300,
    "coin_balance": 360,
    "demo_notice": "演示充值，不会产生真实支付"
  }
}
```

同一次提交写入订单和正数流水。没有支付地址、二维码或外部单号字段。

`GET /api/v1/wallet/ledger?page=1` 按时间降序。每条包含 `id`、`delta`、`balance_after`、`reason`、`ref_id`、`created_at`。

### 7.4 打赏

`POST /api/v1/books/{book_id}/tip`

```json
{ "coins": 10 }
```

`coins` 必须是 10 到 1000 的 10 的倍数。否则 400 `VALIDATION`，message 为「打赏数额不正确」。余额不足为 `COIN_INSUFFICIENT`。成功后余额减少，书籍热度增加相同整数，流水 `reason` 为 `tip`。

```json
{
  "ok": true,
  "data": { "coin_balance": 50, "heat": 10 }
}
```

不可见的书返回 404。

### 7.5 字体与评级表

`GET /api/v1/meta/fonts`

```json
{
  "ok": true,
  "data": {
    "items": [
      { "code": "noto-serif-sc", "name": "思源宋体", "installed": true }
    ]
  }
}
```

六款都要列出。文件不在静态目录时 `installed` 为 false。

`GET /api/v1/meta/ranks` 返回六档称号和 `min_seconds`，顺序从书童到翰林。

### 7.6 源码包

`GET /api/v1/system/source`

部署目录中存在预先放置的 zip 时，返回 `application/zip`，文件名 `online-reader-source.zip`。不存在时 404 `SOURCE_MISSING`。接口不接受 URL 参数。查询字符串忽略。

---

## 8. 字段约束汇总

| 字段 | 约束 |
| --- | --- |
| email | 去空白、转小写、常规邮箱格式、最长 254 |
| username | 去空白后 1 到 10 个码位，无控制字符 |
| password | 8 到 64 个码位，至少 1 个英文字母和 1 个数字 |
| captcha_answer | 去空白后的十进制整数字符串 |
| q | 去空白后 1 到 50 个码位 |
| title | 1 到 80 个码位 |
| author | 1 到 40 个码位 |
| tag | 1 到 10 个码位，最多 8 个 |
| note | 0 到 200 个码位 |
| theme name | 1 到 10 个码位 |
| color | `^#[0-9A-Fa-f]{6}$` |
| brightness | 20 到 100 的整数 |
| font_size_px | 14、16、18、20、22、24、28 |
| line_height | 1.5、1.8、2.0、2.2 |
| content_width_px | 640、800、960 |
| page_mode | `scroll` 或 `chapter` |
| offset | 不小于 0 的整数，不超过本章码位长度 |

---

## 9. 主路径调用顺序

注册并阅读：

1. `GET /captcha?purpose=login` 可与注册并行，注册本身不用验证码。
2. `POST /auth/register`
3. `GET /captcha?purpose=login`
4. `POST /auth/login`
5. `POST /books`
6. `GET /books/{id}/chapters`
7. `PUT /progress/{id}`
8. `POST /shelf/{id}`
9. `GET /shelf?page=1`
10. `POST /reading/heartbeat`

找回：

1. `GET /captcha?purpose=reset`
2. `POST /auth/password/reset`，只此一次读取 `temporary_password`
3. `GET /captcha?purpose=login`
4. `POST /auth/login`，跟随 `redirect` 到改密页
5. `POST /auth/password/change`

演示入账：

1. `GET /wallet/packages`
2. `POST /wallet/recharge`，正文只有 `package_code`
3. `GET /wallet/ledger?page=1`

---

## 10. 与需求的对应

| 接口组 | 覆盖的需求 | 不在接口中的界面行为 |
| --- | --- | --- |
| 验证码、登录、注册、找回、改密 | FR-AUTH-*、SC-01 至 SC-11、SC-25 | 密码圆点、弹窗不可选中、复制按钮属于前端。接口只保证口令出现的位置和次数 |
| 书架、记录、查找、推荐 | FR-SHELF-*、FR-SEARCH-*、FR-RECO-* | 4×5 窗口、滚轮翻窗、空状态链接属于前端。接口固定 20 条一页 |
| 上传与章节 | FR-BOOK-* | 权利确认勾选由 `rights_confirmed=true` 表达 |
| 阅读进度、心跳、书签、划线 | FR-READ-*、FR-STATS-* | 顶栏布局、遮罩透明度、快捷键属于前端。亮度通过设置接口保存 |
| 听书 | FR-LISTEN-* | 没有语音合成接口。前端朗读章节 `content` |
| 钱包与主题 | FR-PAY-*、FR-SET-* | 动画和演示声明属于前端。`demo_notice` 供界面绑定，不能省略 |
| 源码包 | FR-SET-04 | 按钮位于设置页 |

听书不设服务端转写接口。前端不得把章节正文提交到本列表以外的地址。

---

## 11. 实现注意

- 登录失败的对外文案遵守第 3.3 节顺序。自动化测试应分别构造「验证码错且密码错」「验证码对且邮箱不存在」「验证码对且密码错」。
- 验证码答案列可以被集成测试直接读库核对，但任何 HTTP 响应都不能读出它。
- 书架排序在 SQLite 与 MySQL 上都要满足「有阅读时间的在前」。实现时不要依赖某一种数据库默认的 NULL 次序。
- 余额、流水、解锁、热度放在同一次事务中。
- 开发夹具只允许命令创建，不增加 HTTP 种子接口。
