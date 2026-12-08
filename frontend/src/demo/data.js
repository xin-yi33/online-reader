/**
 * 静态演示模式的数据层：加载 tools/export_demo.py 烘出来的 JSON 快照。
 *
 * 数据都在 `frontend/public/demo/` 下，构建后落在 `<base>/demo/`。
 * 演示构建的 base 是 "./"，所以这里统一用相对 document.baseURI 的 URL 拼，
 * 部署到 `https://<user>.github.io/<repo>/` 这种子路径下也不会错。
 *
 * 只有演示构建（VITE_DEMO=1）才会 import 本文件；默认构建里这段代码会被摇掉。
 */

/** 未被拦截的原生 fetch（避免假后端读数据时自己拦自己）。 */
export const nativeFetch = window.fetch.bind(window);

export const demoBase = new URL(import.meta.env.BASE_URL || "./", document.baseURI);

function demoUrl(rel) {
  return new URL(`demo/${rel}`, demoBase).toString();
}

let metaPromise = null;
const bookCache = new Map();

async function fetchJson(url) {
  const response = await nativeFetch(url, { cache: "no-cache" });
  if (!response.ok) {
    throw new Error(`演示数据缺失（${response.status}）：${url}`);
  }
  return response.json();
}

/** meta.json：书目卡片、主题、演示用户、套餐、字体、榜单。进程内缓存一次。 */
export function loadMeta() {
  if (!metaPromise) {
    metaPromise = fetchJson(demoUrl("meta.json")).catch((error) => {
      metaPromise = null;
      throw error;
    });
  }
  return metaPromise;
}

/** books/<id>.json：一本书的全部章节。按 id 缓存，翻章不重复下载。 */
export function loadBook(id) {
  const key = Number(id);
  if (!bookCache.has(key)) {
    const promise = fetchJson(demoUrl(`books/${key}.json`)).catch((error) => {
      bookCache.delete(key);
      throw error;
    });
    bookCache.set(key, promise);
  }
  return bookCache.get(key);
}

/** meta 里存的是相对路径（如 "covers/12.png"），这里补成可用的绝对 URL。 */
export function assetUrl(rel) {
  if (!rel) return "";
  if (/^(?:[a-z]+:)?\/\//i.test(rel) || rel.startsWith("data:")) return rel;
  return new URL(rel, demoBase).toString();
}

export function placeholderCoverUrl() {
  return demoUrl("placeholder-cover.png");
}

export function avatarUrl() {
  return demoUrl("avatar.png");
}
