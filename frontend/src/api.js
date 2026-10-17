import { reactive } from "vue";

export const session = reactive({
  ready: false,
  authenticated: false,
  user: null,
  redirect: "/console",
});

let authRedirect = null;
export function setAuthRedirect(fn) {
  authRedirect = fn;
}

function sessionExpired() {
  if (!session.authenticated) return;
  session.authenticated = false;
  session.user = null;
  if (authRedirect) authRedirect();
}

function csrf() {
  const row = document.cookie.split("; ").find((item) => item.startsWith("read_csrf="));
  return row ? decodeURIComponent(row.slice("read_csrf=".length)) : "";
}

export async function api(path, options = {}) {
  const method = options.method || "GET";
  const headers = { ...(options.headers || {}) };
  if (method !== "GET" && method !== "HEAD") headers["X-CSRF-Token"] = csrf();
  let body;
  if (options.form) body = options.form;
  else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  const response = await fetch(`/api/v1${path}`, { method, headers, body, credentials: "same-origin" });
  const type = response.headers.get("content-type") || "";
  if (!type.includes("json")) {
    if (!response.ok) throw Object.assign(new Error("请求失败"), { code: "INTERNAL" });
    return response;
  }
  const payload = await response.json();
  if (!payload.ok) {
    if (payload.code === "UNAUTHORIZED") sessionExpired();
    throw Object.assign(new Error(payload.message), { code: payload.code, payload });
  }
  return payload.data;
}

export async function ensureCsrf() {
  if (!csrf()) await api("/captcha?purpose=login");
}

export async function refreshSession() {
  try {
    await ensureCsrf();
    const data = await api("/auth/session");
    session.ready = true;
    session.authenticated = !!data.authenticated;
    session.user = data.user || null;
    session.redirect = data.redirect || "/console";
    return data;
  } catch (error) {
    session.ready = true;
    session.authenticated = false;
    session.user = null;
    session.redirect = "/console";
    throw error;
  }
}

export async function downloadFile(path, filename) {
  const response = await fetch(`/api/v1${path}`, { credentials: "same-origin" });
  const type = response.headers.get("content-type") || "";
  if (type.includes("json")) {
    const payload = await response.json();
    throw Object.assign(new Error(payload.message || "请求失败"), { code: payload.code });
  }
  if (!response.ok) throw Object.assign(new Error("请求失败"), { code: "INTERNAL" });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function formatTime(value) {
  if (!value) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(value));
  const pick = (type) => parts.find((part) => part.type === type)?.value || "";
  return `${pick("year")}-${pick("month")}-${pick("day")} ${pick("hour")}:${pick("minute")}`;
}

export function prefersReducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
