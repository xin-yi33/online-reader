/**
 * 静态演示模式的假后端：拦截 `/api/v1/*` 的 fetch，用导出好的 JSON + localStorage 覆盖层
 * 复刻 `reader/routes/*.py` 的响应信封和字段名（{ok:true,data} / {ok:false,code,message}）。
 *
 * 关键约束：
 * - 只在 VITE_DEMO === "1" 的构建里被 main.js 动态 import，默认构建不打包这段代码；
 * - 只接管 `/api/v1/`，其余请求（demo/*.json、字体、图片）原样透传；
 * - 写操作（书架、进度、设置、主题、书签、划线、打赏、充值）落在 localStorage，
 *   刷新后仍在；演示账号固定是导出快照里的 test@example.com。
 *
 * 字段名一律照抄后端（reader/webkit.py 的 book_card / public_user / theme_payload 等），
 * 这样 views/*.vue 一行都不用改。
 */

import { assetUrl, avatarUrl, loadBook, loadMeta, nativeFetch, placeholderCoverUrl } from "./data.js";

const STORAGE_KEY = "reader-demo-state-v1";
const DEMO_NOTICE = "演示充值，不会产生真实支付";
const HEX_COLOR = /^#[0-9A-Fa-f]{6}$/;

// 与 reader/core.py 保持一致
const FONT_SIZES = [14, 16, 18, 20, 22, 24, 28];
const LINE_HEIGHTS = [1.5, 1.8, 2.0, 2.2];
const CONTENT_WIDTHS = [640, 800, 960];

// ---------------------------------------------------------------- 通用小工具

function nowIso() {
  return new Date().toISOString().replace(/\.\d+Z$/, "Z");
}

function okJson(data, status = 200) {
  return new Response(JSON.stringify({ ok: true, data }), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function fail(code, message, status = 400) {
  return new Response(JSON.stringify({ ok: false, code, message }), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function clampPage(value) {
  const page = Number.parseInt(value, 10);
  return Number.isFinite(page) && page >= 1 ? page : 1;
}

function pagination(page, total, pageSize) {
  const size = pageSize || 20;
  return { page, page_size: size, total, page_count: total ? Math.ceil(total / size) : 0 };
}

function pageSlice(items, page, pageSize) {
  const size = pageSize || 20;
  const start = (page - 1) * size;
  return items.slice(start, start + size);
}

function isSubsequence(needle, haystack) {
  let index = 0;
  for (const char of needle) {
    index = haystack.indexOf(char, index);
    if (index < 0) return false;
    index += 1;
  }
  return true;
}

function rankFor(ranks, seconds) {
  let current = ranks[0] || { code: "child", name: "书童" };
  for (const item of ranks) {
    if (seconds >= item.min_seconds) current = item;
  }
  return { code: current.code, name: current.name };
}

function readingLabel(rank, seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${rank.name} · 已阅读 ${hours} 小时 ${minutes} 分`;
}

// ---------------------------------------------------------------- 本地覆盖层

class DemoStore {
  constructor(snapshot) {
    this.state = snapshot;
    this.restore();
  }

  restore() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (!saved || saved.generatedAt !== this.state.generatedAt || !saved.state) return;
      const next = { ...this.state, ...saved.state };
      next.settings = { ...this.state.settings, ...(saved.state.settings || {}) };
      next.progress = { ...(saved.state.progress || {}) };
      this.state = next;
    } catch {
      // 隐私模式或坏数据：直接用导出快照兜底
    }
  }

  save() {
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ generatedAt: this.state.generatedAt, state: this.state }),
      );
    } catch {
      // 写不进去也不影响当前会话
    }
  }
}

function createStore(meta) {
  const user = meta.user;
  const snapshot = {
    generatedAt: meta.generated_at,
    authenticated: false,
    username: user.username,
    coin_balance: Number(user.coin_balance) || 0,
    reading_seconds: Number(user.reading_seconds) || 0,
    settings: { ...user.settings },
    // 真实快照里 test 用户的书架是空的；demo_shelf 是导出时挑出来让演示首屏有书的补全
    shelf: [...(user.demo_shelf || [])],
    progress: {},
    unlocks: [...(user.theme_unlocks || [])],
    customThemes: [],
    bookmarks: [...(user.bookmarks || [])],
    highlights: [...(user.highlights || [])],
    ledger: [...(user.ledger || [])],
    heat: {},
    seq: 1,
  };
  for (const item of user.progress || []) {
    snapshot.progress[item.book_id] = {
      book_id: item.book_id,
      chapter_id: item.chapter_id,
      offset: item.offset || 0,
      progress_ratio: item.progress_ratio || 0,
      last_read_at: item.last_read_at || null,
    };
  }
  const ids = [
    ...snapshot.bookmarks.map((item) => item.id),
    ...snapshot.highlights.map((item) => item.id),
    ...snapshot.ledger.map((item) => item.id),
  ];
  snapshot.seq = ids.length ? Math.max(...ids) + 1 : 1;
  return new DemoStore(snapshot);
}

// ---------------------------------------------------------------- 响应体构造

function bookRow(meta, id) {
  const bookId = Number(id);
  return meta.books.find((row) => row.id === bookId) || null;
}

async function bookData(id) {
  try {
    const payload = await loadBook(id);
    return payload && Array.isArray(payload.chapters) ? payload : null;
  } catch {
    return null;
  }
}

function currentHeat(state, row) {
  return Number(state.heat[row.id] ?? row.heat ?? 0);
}

function bookCard(meta, state, row) {
  const progress = state.progress[row.id] || null;
  return {
    id: row.id,
    title: row.title,
    author: row.author,
    cover_url: row.cover ? assetUrl(row.cover) : placeholderCoverUrl(),
    has_cover_image: !!row.has_cover_image,
    visibility: row.visibility,
    format: row.format,
    tags: row.tags || [],
    word_count: Number(row.word_count) || 0,
    chapter_count: Number(row.chapter_count) || 0,
    last_read_at: progress ? progress.last_read_at : null,
    favorited: state.shelf.includes(row.id),
    progress_ratio: progress ? Number(progress.progress_ratio) || 0 : 0,
  };
}

function publicUser(meta, state) {
  const seconds = Number(state.reading_seconds) || 0;
  const rank = rankFor(meta.ranks, seconds);
  return {
    id: meta.user.id,
    email: meta.user.email,
    username: state.username,
    avatar_url: avatarUrl(),
    created_at: meta.user.created_at,
    reading_seconds: seconds,
    rank,
    reading_label: readingLabel(rank, seconds),
    coin_balance: Number(state.coin_balance) || 0,
    must_change_password: false,
  };
}

function themeById(meta, state, id) {
  const themeId = Number(id);
  return (
    state.customThemes.find((item) => item.id === themeId) ||
    meta.themes.find((item) => item.id === themeId) ||
    null
  );
}

function themePayload(meta, state, theme) {
  const price = Number(theme.price_coins) || 0;
  const unlocked = theme.kind === "custom" || price === 0 || state.unlocks.includes(theme.id);
  return {
    id: theme.id,
    code: theme.code,
    name: theme.name,
    kind: theme.kind,
    background: theme.background,
    text_color: theme.text_color,
    font_family: theme.font_family,
    price_coins: price,
    unlocked,
    applied: Number(state.settings.theme_id) === theme.id,
    preview_text: theme.preview_text || "永夜有光",
  };
}

function settingsPayload(meta, state) {
  const theme = themeById(meta, state, state.settings.theme_id) || themeById(meta, state, 1);
  const summary = theme
    ? { id: theme.id, code: theme.code, name: theme.name, background: theme.background, text_color: theme.text_color }
    : { id: 1, code: "light", name: "浅色", background: "#F7F3E8", text_color: "#2B2B2B" };
  return {
    font_family: state.settings.font_family,
    font_size_px: Number(state.settings.font_size_px),
    line_height: Number(state.settings.line_height),
    brightness: Number(state.settings.brightness),
    content_width_px: Number(state.settings.content_width_px),
    page_mode: state.settings.page_mode,
    theme_id: summary.id,
    theme: summary,
  };
}

function validateSettings(meta, state, body) {
  const bad = { ok: false, message: "设置值不正确" };
  if (!meta.fonts.some((item) => item.code === body.font_family)) return bad;
  if (!FONT_SIZES.includes(Number(body.font_size_px))) return bad;
  const height = Number(body.line_height);
  if (!LINE_HEIGHTS.some((item) => Math.abs(item - height) < 0.001)) return bad;
  const brightness = Number(body.brightness);
  if (!Number.isFinite(brightness) || brightness < 20 || brightness > 100) return bad;
  if (!CONTENT_WIDTHS.includes(Number(body.content_width_px))) return bad;
  if (!["scroll", "chapter"].includes(body.page_mode)) return bad;
  const theme = themeById(meta, state, body.theme_id);
  if (!theme) return bad;
  if (!themePayload(meta, state, theme).unlocked) return bad;
  return {
    ok: true,
    value: {
      font_family: body.font_family,
      font_size_px: Number(body.font_size_px),
      line_height: height,
      brightness: Math.round(brightness),
      content_width_px: Number(body.content_width_px),
      page_mode: body.page_mode,
      theme_id: theme.id,
    },
  };
}

// ---------------------------------------------------------------- 路由

function route(meta, store, ctx) {
  return handleRoute(meta, store, ctx);
}

async function handleRoute(meta, store, ctx) {
  const state = store.state;
  const { method, path, query, body } = ctx;
  let m;

  // ---- 基础 ----
  if (path === "/health" && method === "GET") return okJson({ status: "up" });

  if (path === "/captcha" && method === "GET") {
    const purpose = query.get("purpose");
    if (purpose !== "login" && purpose !== "reset") return fail("VALIDATION", "验证码用途不正确");
    return okJson({
      captcha_id: `demo-${Math.random().toString(36).slice(2, 10)}`,
      question: "静态演示版：验证码随便填",
      expires_in_seconds: 120,
    });
  }

  // ---- 账号 ----
  if (path === "/auth/session" && method === "GET") {
    if (!state.authenticated) return okJson({ authenticated: false });
    return okJson({ authenticated: true, user: publicUser(meta, state), redirect: "/console" });
  }

  if (path === "/auth/login" && method === "POST") {
    state.authenticated = true;
    store.save();
    return okJson({ user: publicUser(meta, state), redirect: "/console" });
  }

  if (path === "/auth/logout" && method === "POST") {
    state.authenticated = false;
    store.save();
    return okJson({ redirect: "/login" });
  }

  if (path === "/auth/register" && method === "POST") {
    return okJson({ redirect: "/login", demo_notice: "静态演示版不会真的建账号，直接登录即可。" }, 201);
  }

  if (path === "/auth/password/reset" && method === "POST") {
    return okJson({
      temporary_password: "Demo1234",
      expires_in_seconds: 1800,
      must_change_password: true,
      notice: "静态演示版编出来的临时密码：真部署才会写库并让旧会话失效。",
    });
  }

  if (path === "/auth/password/change" && method === "POST") {
    return okJson({ redirect: "/console" });
  }

  // ---- 个人资料 ----
  if (path === "/me" && method === "GET") return okJson(publicUser(meta, state));

  if (path === "/me" && (method === "PATCH" || method === "PUT")) {
    const name = typeof body.username === "string" ? body.username.trim() : "";
    if (!name || [...name].length > 10 || /\s/.test(name)) return fail("USERNAME_INVALID");
    state.username = name;
    store.save();
    return okJson(publicUser(meta, state));
  }

  if (path === "/me/avatar" && method === "POST") {
    return fail("FILE_TYPE", "静态演示版不接收头像：GitHub Pages 上没有后端，图片存不下来。");
  }

  if (path === "/me/avatar" && method === "GET") {
    return nativeFetch(avatarUrl());
  }

  if (path === "/me/settings" && method === "GET") return okJson(settingsPayload(meta, state));

  if (path === "/me/settings" && (method === "PUT" || method === "PATCH")) {
    const checked = validateSettings(meta, state, body);
    if (!checked.ok) return fail("VALIDATION", checked.message);
    state.settings = checked.value;
    store.save();
    return okJson(settingsPayload(meta, state));
  }

  if (path === "/meta/fonts" && method === "GET") return okJson({ items: meta.fonts });

  if (path === "/meta/ranks" && method === "GET") return okJson({ items: meta.ranks });

  // ---- 书库 ----
  if (path === "/books" && method === "GET") {
    const page = clampPage(query.get("page"));
    const items = pageSlice(meta.books, page, meta.page_size).map((row) => bookCard(meta, state, row));
    return okJson({ items, pagination: pagination(page, meta.books.length, meta.page_size) });
  }

  if (path === "/books" && method === "POST") {
    return fail("FORBIDDEN", "静态演示版不支持上传：GitHub Pages 上只有静态文件，要真上传请按 deploy/DEPLOY.md 起后端。");
  }

  if (path === "/books/search" && method === "GET") {
    const text = (query.get("q") || "").trim();
    if (!text) return fail("QUERY_REQUIRED");
    if ([...text].length > 50) return fail("VALIDATION", "查找词过长");
    const folded = text.toLowerCase();
    const ranked = [];
    for (const row of meta.books) {
      const title = String(row.title).toLowerCase();
      let rank = -1;
      if (title.startsWith(folded)) rank = 0;
      else if (title.includes(folded)) rank = 1;
      else if (isSubsequence(folded, title)) rank = 2;
      else if (
        String(row.author).toLowerCase().includes(folded) ||
        (row.tags || []).some((tag) => String(tag).toLowerCase().includes(folded))
      ) {
        rank = 3;
      }
      if (rank >= 0) ranked.push({ rank, title: row.title, row });
    }
    ranked.sort((left, right) => left.rank - right.rank || String(left.title).localeCompare(String(right.title), "zh-Hans-CN"));
    const page = clampPage(query.get("page"));
    const items = pageSlice(ranked, page, meta.page_size).map((item) => bookCard(meta, state, item.row));
    return okJson({
      items,
      message: ranked.length ? "" : "查找不到",
      pagination: pagination(page, ranked.length, meta.page_size),
    });
  }

  if (path === "/books/recommend" && method === "GET") {
    const hasHistory = Object.keys(state.progress).length > 0;
    const candidates = meta.books
      .filter((row) => !state.shelf.includes(row.id) && Number(row.owner_user_id) !== Number(meta.user.id))
      .sort(
        (left, right) =>
          (Number(right.read_user_count) || 0) - (Number(left.read_user_count) || 0) ||
          Number(right.id) - Number(left.id),
      );
    const page = clampPage(query.get("page"));
    const items = pageSlice(candidates, page, meta.page_size).map((row) => ({
      ...bookCard(meta, state, row),
      score: 0,
      reason: hasHistory ? "综合热度与新书" : "近期较多人打开",
    }));
    return okJson({ items, pagination: pagination(page, candidates.length, meta.page_size) });
  }

  if (path === "/books/mine" && method === "GET") {
    return okJson({ items: [], pagination: pagination(clampPage(query.get("page")), 0, meta.page_size) });
  }

  if ((m = path.match(/^\/books\/(\d+)$/))) {
    const row = bookRow(meta, m[1]);
    if (!row) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    if (method === "GET") {
      return okJson({
        ...bookCard(meta, state, row),
        description: "",
        heat: currentHeat(state, row),
        read_user_count: Number(row.read_user_count) || 0,
        owner_is_me: Number(row.owner_user_id) === Number(meta.user.id),
      });
    }
    if (method === "DELETE") return fail("FORBIDDEN", "演示书库是只读快照，删不了。", 403);
  }

  if ((m = path.match(/^\/books\/(\d+)\/chapters$/)) && method === "GET") {
    const data = await bookData(m[1]);
    if (!data) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    return okJson({
      items: data.chapters.map((chapter) => ({
        id: chapter.id,
        index: chapter.index,
        title: chapter.title,
        word_count: chapter.word_count,
      })),
    });
  }

  if ((m = path.match(/^\/books\/(\d+)\/chapters\/(\d+)$/)) && method === "GET") {
    const data = await bookData(m[1]);
    if (!data) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    const chapterId = Number(m[2]);
    const index = data.chapters.findIndex((chapter) => chapter.id === chapterId);
    if (index < 0) return fail("NOT_FOUND", "找不到对应内容", 404);
    const chapter = data.chapters[index];
    return okJson({
      id: chapter.id,
      book_id: Number(m[1]),
      index: chapter.index,
      title: chapter.title,
      content: chapter.content,
      word_count: chapter.word_count,
      prev_chapter_id: index > 0 ? data.chapters[index - 1].id : null,
      next_chapter_id: index < data.chapters.length - 1 ? data.chapters[index + 1].id : null,
    });
  }

  if ((m = path.match(/^\/books\/(\d+)\/cover$/)) && method === "GET") {
    const row = bookRow(meta, m[1]);
    if (!row) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    return nativeFetch(row.cover ? assetUrl(row.cover) : placeholderCoverUrl());
  }

  if ((m = path.match(/^\/books\/(\d+)\/download$/)) && method === "GET") {
    return fail("FORBIDDEN", "静态演示版不提供原文件下载：Pages 上没有 data/files。", 403);
  }

  if ((m = path.match(/^\/books\/(\d+)\/tip$/)) && method === "POST") {
    const row = bookRow(meta, m[1]);
    if (!row) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    const coins = Number(body.coins);
    if (!Number.isInteger(coins) || coins < 10 || coins > 1000 || coins % 10 !== 0) {
      return fail("VALIDATION", "打赏数额不正确");
    }
    if (Number(state.coin_balance) < coins) return fail("COIN_INSUFFICIENT");
    state.coin_balance = Number(state.coin_balance) - coins;
    state.heat[row.id] = currentHeat(state, row) + coins;
    state.ledger.unshift({
      id: state.seq++,
      delta: -coins,
      balance_after: state.coin_balance,
      reason: "tip",
      ref_id: String(row.id),
      created_at: nowIso(),
    });
    store.save();
    return okJson({ coin_balance: state.coin_balance, heat: state.heat[row.id] });
  }

  // ---- 书签 / 划线 ----
  if ((m = path.match(/^\/books\/(\d+)\/bookmarks$/))) {
    const bookId = Number(m[1]);
    if (!bookRow(meta, bookId)) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    if (method === "GET") {
      const items = state.bookmarks
        .filter((item) => Number(item.book_id) === bookId)
        .sort((left, right) => String(left.created_at).localeCompare(String(right.created_at)) || left.id - right.id);
      return okJson({ items });
    }
    if (method === "POST") {
      const data = await bookData(bookId);
      if (!data) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
      const chapterId = Number(body.chapter_id);
      const offset = Number(body.offset);
      const chapter = data.chapters.find((item) => item.id === chapterId);
      if (!chapter || !Number.isFinite(offset) || offset < 0 || offset > chapter.content.length) {
        return fail("VALIDATION", "阅读位置不正确");
      }
      const existing = state.bookmarks.find(
        (item) => Number(item.book_id) === bookId && item.chapter_id === chapterId && item.offset === offset,
      );
      if (existing) return okJson(existing);
      const created = { id: state.seq++, book_id: bookId, chapter_id: chapterId, offset, created_at: nowIso() };
      state.bookmarks.push(created);
      store.save();
      return okJson(created, 201);
    }
  }

  if ((m = path.match(/^\/books\/(\d+)\/highlights$/))) {
    const bookId = Number(m[1]);
    if (!bookRow(meta, bookId)) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    if (method === "GET") {
      const items = state.highlights
        .filter((item) => Number(item.book_id) === bookId)
        .sort((left, right) => String(left.created_at).localeCompare(String(right.created_at)) || left.id - right.id);
      return okJson({ items });
    }
    if (method === "POST") {
      const data = await bookData(bookId);
      if (!data) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
      const note = typeof body.note === "string" ? body.note : "";
      if ([...note].length > 200) return fail("VALIDATION", "笔记过长");
      const chapterId = Number(body.chapter_id);
      const start = Number(body.start_offset);
      const end = Number(body.end_offset);
      const chapter = data.chapters.find((item) => item.id === chapterId);
      const length = chapter ? chapter.content.length : -1;
      if (!chapter || !Number.isFinite(start) || !Number.isFinite(end) || !(0 <= start && start < end && end <= length)) {
        return fail("VALIDATION", "划线位置不正确");
      }
      const created = {
        id: state.seq++,
        book_id: bookId,
        chapter_id: chapterId,
        start_offset: start,
        end_offset: end,
        note,
        created_at: nowIso(),
      };
      state.highlights.push(created);
      store.save();
      return okJson(created, 201);
    }
  }

  if ((m = path.match(/^\/bookmarks\/(\d+)$/)) && method === "DELETE") {
    const id = Number(m[1]);
    const index = state.bookmarks.findIndex((item) => item.id === id);
    if (index < 0) return fail("NOT_FOUND", "找不到对应内容", 404);
    state.bookmarks.splice(index, 1);
    store.save();
    return okJson({ deleted: true });
  }

  if ((m = path.match(/^\/highlights\/(\d+)$/)) && method === "DELETE") {
    const id = Number(m[1]);
    const index = state.highlights.findIndex((item) => item.id === id);
    if (index < 0) return fail("NOT_FOUND", "找不到对应内容", 404);
    state.highlights.splice(index, 1);
    store.save();
    return okJson({ deleted: true });
  }

  // ---- 书架 / 记录 / 下载 ----
  if (path === "/shelf" && method === "GET") {
    const rows = state.shelf.map((id) => bookRow(meta, id)).filter(Boolean);
    rows.sort((left, right) => {
      const leftAt = state.progress[left.id]?.last_read_at || "";
      const rightAt = state.progress[right.id]?.last_read_at || "";
      if (leftAt && rightAt) return String(rightAt).localeCompare(String(leftAt)) || Number(right.id) - Number(left.id);
      if (leftAt) return -1;
      if (rightAt) return 1;
      return Number(right.id) - Number(left.id);
    });
    const page = clampPage(query.get("page"));
    return okJson({
      items: pageSlice(rows, page, meta.page_size).map((row) => bookCard(meta, state, row)),
      pagination: pagination(page, rows.length, meta.page_size),
    });
  }

  if ((m = path.match(/^\/shelf\/(\d+)$/))) {
    const bookId = Number(m[1]);
    if (!bookRow(meta, bookId)) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    if (method === "POST") {
      if (!state.shelf.includes(bookId)) state.shelf.push(bookId);
      store.save();
      return okJson({ book_id: bookId, favorited: true });
    }
    if (method === "DELETE") {
      state.shelf = state.shelf.filter((id) => id !== bookId);
      store.save();
      return okJson({ book_id: bookId, favorited: false });
    }
  }

  if ((m = path.match(/^\/progress\/(\d+)$/))) {
    const bookId = Number(m[1]);
    const row = bookRow(meta, bookId);
    if (!row) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
    if (method === "GET") {
      const progress = state.progress[bookId];
      if (!progress) {
        return okJson({ book_id: bookId, chapter_id: null, offset: 0, progress_ratio: 0, last_read_at: null });
      }
      return okJson({ ...progress });
    }
    if (method === "PUT" || method === "POST") {
      const data = await bookData(bookId);
      if (!data) return fail("BOOK_NOT_FOUND", "找不到这本书", 404);
      const chapterId = Number(body.chapter_id);
      const offset = Number(body.offset);
      const chapter = data.chapters.find((item) => item.id === chapterId);
      if (!chapter || !Number.isFinite(offset) || offset < 0 || offset > chapter.content.length) {
        return fail("VALIDATION", "阅读位置不正确");
      }
      let prior = 0;
      for (const item of data.chapters) {
        if (item.index < chapter.index) prior += Number(item.word_count) || 0;
      }
      const total = Number(row.word_count) || 1;
      const ratio = Math.min(1, Math.max(0, (prior + offset) / total));
      state.progress[bookId] = {
        book_id: bookId,
        chapter_id: chapterId,
        offset,
        progress_ratio: ratio,
        last_read_at: nowIso(),
      };
      store.save();
      return okJson({ ...state.progress[bookId] });
    }
  }

  if (path === "/reading/heartbeat" && method === "POST") {
    const delta = Number(body.client_delta_seconds);
    if (!Number.isFinite(delta)) return fail("VALIDATION", "心跳参数不正确");
    let counted = 0;
    if (body.visible === true && body.focused === true && body.active_within_60s === true) {
      counted = Math.min(60, Math.max(1, Math.round(delta)));
      state.reading_seconds = (Number(state.reading_seconds) || 0) + counted;
      store.save();
    }
    const rank = rankFor(meta.ranks, state.reading_seconds);
    return okJson({
      counted_seconds: counted,
      reading_seconds: state.reading_seconds,
      rank,
      reading_label: readingLabel(rank, state.reading_seconds),
    });
  }

  if (path === "/history" && method === "GET") {
    const rows = meta.books
      .filter((row) => state.progress[row.id])
      .sort(
        (left, right) =>
          String(state.progress[right.id].last_read_at || "").localeCompare(
            String(state.progress[left.id].last_read_at || ""),
          ) || Number(right.id) - Number(left.id),
      );
    const page = clampPage(query.get("page"));
    return okJson({
      items: pageSlice(rows, page, meta.page_size).map((row) => bookCard(meta, state, row)),
      pagination: pagination(page, rows.length, meta.page_size),
    });
  }

  if (path === "/downloads" && method === "GET") {
    const rows = meta.books.slice().sort((left, right) => {
      const leftAt = state.progress[left.id]?.last_read_at || "";
      const rightAt = state.progress[right.id]?.last_read_at || "";
      if (leftAt && rightAt) return String(rightAt).localeCompare(String(leftAt));
      if (leftAt) return -1;
      if (rightAt) return 1;
      return String(left.title).localeCompare(String(right.title), "zh-Hans-CN");
    });
    const page = clampPage(query.get("page"));
    return okJson({
      items: pageSlice(rows, page, meta.page_size).map((row) => ({
        ...bookCard(meta, state, row),
        file_size: Number(row.file_size) || 0,
        download_url: `/api/v1/books/${row.id}/download`,
      })),
      pagination: pagination(page, rows.length, meta.page_size),
    });
  }

  // ---- 主题 ----
  if (path === "/themes" && method === "GET") {
    const list = [...meta.themes, ...state.customThemes].map((theme) => themePayload(meta, state, theme));
    const page = clampPage(query.get("page"));
    return okJson({
      items: pageSlice(list, page, meta.page_size),
      pagination: pagination(page, list.length, meta.page_size),
    });
  }

  if (path === "/themes" && method === "POST") {
    const name = typeof body.name === "string" ? body.name.trim() : "";
    if (!name || [...name].length > 10 || /\s/.test(name)) return fail("VALIDATION", "主题格式不正确");
    if (!HEX_COLOR.test(body.background || "") || !HEX_COLOR.test(body.text_color || "")) {
      return fail("VALIDATION", "主题格式不正确");
    }
    if (!meta.fonts.some((item) => item.code === body.font_family)) return fail("VALIDATION", "主题格式不正确");
    if (state.customThemes.length >= 5) return fail("VALIDATION", "自定义主题最多5个");
    const theme = {
      id: 9000 + state.seq++,
      code: null,
      name,
      kind: "custom",
      background: body.background,
      text_color: body.text_color,
      font_family: body.font_family,
      price_coins: 0,
      preview_text: "永夜有光",
    };
    state.customThemes.push(theme);
    store.save();
    return okJson(themePayload(meta, state, theme), 201);
  }

  if ((m = path.match(/^\/themes\/(\d+)\/apply$/)) && method === "POST") {
    const theme = themeById(meta, state, m[1]);
    if (!theme) return fail("NOT_FOUND", "找不到对应内容", 404);
    if (!themePayload(meta, state, theme).unlocked) return fail("THEME_LOCKED");
    state.settings = { ...state.settings, theme_id: theme.id };
    store.save();
    return okJson(themePayload(meta, state, theme));
  }

  if ((m = path.match(/^\/themes\/(\d+)\/unlock$/)) && method === "POST") {
    const theme = themeById(meta, state, m[1]);
    if (!theme) return fail("NOT_FOUND", "找不到对应内容", 404);
    const price = Number(theme.price_coins) || 0;
    if (!themePayload(meta, state, theme).unlocked) {
      if (Number(state.coin_balance) < price) return fail("COIN_INSUFFICIENT");
      state.coin_balance = Number(state.coin_balance) - price;
      state.unlocks.push(theme.id);
      state.ledger.unshift({
        id: state.seq++,
        delta: -price,
        balance_after: state.coin_balance,
        reason: "unlock",
        ref_id: String(theme.id),
        created_at: nowIso(),
      });
    }
    state.settings = { ...state.settings, theme_id: theme.id };
    store.save();
    return okJson({ theme_id: theme.id, coin_balance: state.coin_balance, applied: true });
  }

  if ((m = path.match(/^\/themes\/(\d+)$/)) && method === "DELETE") {
    const id = Number(m[1]);
    const index = state.customThemes.findIndex((item) => item.id === id);
    if (index < 0) return fail("FORBIDDEN", "预置主题删不掉。", 403);
    state.customThemes.splice(index, 1);
    if (Number(state.settings.theme_id) === id) state.settings = { ...state.settings, theme_id: 1 };
    store.save();
    return okJson({ deleted: true, theme_id: Number(state.settings.theme_id) });
  }

  // ---- 钱包 ----
  if (path === "/wallet" && method === "GET") {
    return okJson({ coin_balance: Number(state.coin_balance) || 0, demo_notice: DEMO_NOTICE });
  }

  if (path === "/wallet/packages" && method === "GET") return okJson({ items: meta.packages });

  if (path === "/wallet/ledger" && method === "GET") {
    const page = clampPage(query.get("page"));
    return okJson({
      items: pageSlice(state.ledger, page, meta.page_size),
      pagination: pagination(page, state.ledger.length, meta.page_size),
    });
  }

  if (path === "/wallet/recharge" && method === "POST") {
    const pack = meta.packages.find((item) => item.code === body.package_code);
    if (!pack) return fail("VALIDATION", "没有这个演示套餐");
    const coins = Number(pack.coins) || 0;
    state.coin_balance = (Number(state.coin_balance) || 0) + coins;
    state.ledger.unshift({
      id: state.seq++,
      delta: coins,
      balance_after: state.coin_balance,
      reason: "recharge",
      ref_id: String(state.ledger.length + 1),
      created_at: nowIso(),
    });
    store.save();
    return okJson({
      package_code: pack.code,
      credited_coins: coins,
      coin_balance: state.coin_balance,
      demo_notice: DEMO_NOTICE,
    });
  }

  if (path === "/system/source" && method === "GET") {
    return fail("SOURCE_MISSING", "静态演示版没有源码包下载。", 404);
  }

  return fail("NOT_FOUND", `静态演示版没有实现这个接口：/api/v1${path}`, 404);
}

// ---------------------------------------------------------------- 拦截与安装

function ensureCsrfCookie() {
  const present = document.cookie.split("; ").some((item) => item.startsWith("read_csrf="));
  if (present) return;
  document.cookie = "read_csrf=demo-csrf-token; path=/; max-age=604800; samesite=Lax";
}

function installBanner(meta) {
  document.documentElement.dataset.demo = "1";
  const bar = document.createElement("div");
  bar.id = "demo-mode-banner";
  bar.textContent = "静态演示版 · GitHub Pages 纯静态快照：登录 / 上传 / 充值都不会产生真实数据";
  bar.title = `演示数据生成时间：${meta.generated_at}（重新导出：python tools/export_demo.py）`;
  Object.assign(bar.style, {
    position: "fixed",
    left: "50%",
    bottom: "10px",
    transform: "translateX(-50%)",
    zIndex: "9999",
    maxWidth: "92vw",
    padding: "6px 16px",
    borderRadius: "999px",
    background: "rgba(140, 47, 40, 0.92)",
    color: "#f8efe6",
    font: "500 12px/1.5 system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif",
    letterSpacing: "0.06em",
    textAlign: "center",
    boxShadow: "0 8px 20px rgba(0, 0, 0, 0.28)",
    pointerEvents: "none",
    whiteSpace: "nowrap",
    overflow: "hidden",
    textOverflow: "ellipsis",
  });
  document.body.appendChild(bar);
}

function dispatch(meta, store, url, init) {
  const method = String((init && init.method) || "GET").toUpperCase();
  let body = {};
  if (init && typeof init.body === "string" && init.body) {
    try {
      body = JSON.parse(init.body);
    } catch {
      body = {};
    }
  }
  const path = url.pathname.slice("/api/v1".length) || "/";
  return route(meta, store, { method, path, query: url.searchParams, body }).catch((error) =>
    fail("INTERNAL", `演示后端异常：${error && error.message ? error.message : String(error)}`, 500),
  );
}

/**
 * 安装假后端。返回 Promise，main.js 在挂载 Vue 之前 await，保证首个 /auth/session 就被接管。
 */
export async function installDemoBackend() {
  const meta = await loadMeta();
  const store = createStore(meta);
  const native = window.fetch.bind(window);

  window.fetch = (input, init) => {
    let rawUrl = "";
    if (typeof input === "string") rawUrl = input;
    else if (input && typeof input.url === "string") rawUrl = input.url;
    else rawUrl = String(input);

    let parsed = null;
    try {
      parsed = new URL(rawUrl, window.location.href);
    } catch {
      return native(input, init);
    }
    if (!parsed.pathname.startsWith("/api/v1/")) return native(input, init);
    return dispatch(meta, store, parsed, init);
  };

  ensureCsrfCookie();
  if (document.body) installBanner(meta);
  else document.addEventListener("DOMContentLoaded", () => installBanner(meta), { once: true });

  console.info(
    `[demo] 静态演示模式已启用：${meta.books.length} 本书 / ${meta.counts?.chapters ?? "?"} 章，数据生成于 ${meta.generated_at}`,
  );
}
