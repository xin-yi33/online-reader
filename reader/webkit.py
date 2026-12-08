"""HTTP 共享件：响应信封、会话/CSRF、限流、审计与书籍查询助手。

答案、口令不进入响应和日志。
"""

from __future__ import annotations

import hashlib
import json
import secrets
import traceback
import unicodedata
from datetime import timedelta
from pathlib import Path

from flask import Flask, current_app, g, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from . import books as bookfiles
from . import config
from . import redis_client
from .redis_client import hold_lock
from .core import (
    DEFAULT_SETTINGS,
    FONT_CODES,
    FONT_NAMES,
    FONT_SIZES,
    LINE_HEIGHTS,
    CONTENT_WIDTHS,
    MESSAGES,
    PACKAGES,
    RANKS,
    captcha_question,
    clamp_page,
    code_len,
    dummy_verify,
    hash_password,
    has_control_or_space,
    is_subsequence,
    iso,
    make_temp_password,
    near,
    normalize_email,
    pagination,
    parse_captcha_answer,
    parse_iso,
    password_ok,
    rank_for,
    reading_label,
    slice_page,
    utcnow,
    valid_username,
    verify_password,
)
from .db import ROOT, connect, data_dir, font_dirs, init_db, many, one, settings_of, source_zip

def fail(code: str, status: int | None = None, message: str | None = None):
    default_status, default_message = MESSAGES[code]
    body = {"ok": False, "code": code, "message": message or default_message}
    response = jsonify(body)
    response.status_code = status or default_status
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    return response


def ok(data, status: int = 200):
    response = jsonify({"ok": True, "data": data})
    response.status_code = status
    response.headers["Content-Type"] = "application/json; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    return response


def audit(action: str, detail: str = "", user_id: int | None = None) -> None:
    """敏感操作落审计表 + 应用日志。detail 不写口令、验证码答案。"""
    try:
        db = g.get("db")
        if db is not None:
            db.execute(
                "INSERT INTO audit_events (user_id, action, detail, ip, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id or (g.user["id"] if g.get("user") else None), action, detail[:200], client_ip(), iso(utcnow())),
            )
        current_app.logger.info("audit %s %s", action, detail[:120])
    except Exception:
        current_app.logger.exception("audit write failed")


def cookie_secure() -> bool:
    forced = config.secure_cookies()
    return request.is_secure if forced is None else forced


def csrf_ok() -> bool:
    cookie = request.cookies.get("read_csrf") or ""
    header = request.headers.get("X-CSRF-Token") or ""
    if not cookie or not header or len(cookie) != len(header):
        return False
    return secrets.compare_digest(cookie, header)


def session_key(token: str) -> str:
    """库里只存哈希，库文件泄露时不能拿 token 原文重放会话。"""
    return hashlib.sha256(token.encode()).hexdigest()


def load_user():
    token = request.cookies.get("read_session")
    if not token:
        return None
    now = iso(utcnow())
    return one(
        g.db,
        """
        SELECT u.* FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token = ? AND s.expires_at > ?
        """,
        (session_key(token), now),
    )


def require_user():
    if not g.user:
        return fail("UNAUTHORIZED")
    return None


def client_ip() -> str:
    return request.remote_addr or "unknown"


def _redis_for_rate() -> object | None:
    """auto 模式下返回可用 Redis 客户端；db/off 或驱动缺失时 None。"""
    if config.rate_limit_mode() != "auto":
        return None
    return redis_client.get_client()


def too_many(bucket: str, limit: int, seconds: int) -> bool:
    if config.rate_limit_mode() == "off":
        return False
    client = _redis_for_rate()
    if client is not None:
        try:
            return redis_client.rate_hit(client, bucket, seconds) > limit
        except Exception:
            current_app.logger.warning("redis rate_hit failed, fallback to sqlite", exc_info=True)
    now = utcnow()
    cutoff = iso(now - timedelta(seconds=seconds))
    g.db.execute("DELETE FROM rate_events WHERE created_at < ?", (iso(now - timedelta(hours=2)),))
    row = one(
        g.db,
        "SELECT COUNT(*) AS n FROM rate_events WHERE bucket = ? AND created_at >= ?",
        (bucket, cutoff),
    )
    g.db.execute(
        "INSERT INTO rate_events (bucket, created_at) VALUES (?, ?)",
        (bucket, iso(now)),
    )
    return int(row["n"]) >= limit


def count_bucket(bucket: str, seconds: int) -> int:
    if config.rate_limit_mode() == "off":
        return 0
    client = _redis_for_rate()
    if client is not None:
        try:
            return redis_client.rate_count(client, bucket)
        except Exception:
            current_app.logger.warning("redis rate_count failed, fallback to sqlite", exc_info=True)
    cutoff = iso(utcnow() - timedelta(seconds=seconds))
    row = one(
        g.db,
        "SELECT COUNT(*) AS n FROM rate_events WHERE bucket = ? AND created_at >= ?",
        (bucket, cutoff),
    )
    return int(row["n"])


def record_event(bucket: str, seconds: int) -> None:
    """计一次已发生事件（如重置密码成功），窗口须与对应 count_bucket 一致。"""
    if config.rate_limit_mode() == "off":
        return
    client = _redis_for_rate()
    if client is not None:
        try:
            redis_client.rate_hit(client, bucket, seconds)
            return
        except Exception:
            current_app.logger.warning("redis record_event failed, fallback to sqlite", exc_info=True)
    g.db.execute(
        "INSERT INTO rate_events (bucket, created_at) VALUES (?, ?)",
        (bucket, iso(utcnow())),
    )


def set_csrf(response):
    if request.cookies.get("read_csrf"):
        return response
    response.set_cookie(
        "read_csrf",
        secrets.token_urlsafe(32),
        max_age=7 * 24 * 3600,
        httponly=False,
        samesite="Lax",
        secure=cookie_secure(),
        path="/",
    )
    return response


def set_session_cookie(response, token: str):
    response.set_cookie(
        "read_session",
        token,
        max_age=604800,
        httponly=True,
        samesite="Lax",
        secure=cookie_secure(),
        path="/",
    )
    return response


def clear_session_cookie(response):
    response.set_cookie(
        "read_session",
        "",
        max_age=0,
        httponly=True,
        samesite="Lax",
        secure=cookie_secure(),
        path="/",
    )
    return response


def issue_session(user_id: int) -> str:
    old = request.cookies.get("read_session")
    if old:
        g.db.execute("DELETE FROM sessions WHERE token = ?", (session_key(old),))
    token = secrets.token_urlsafe(32)
    now = utcnow()
    g.db.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (session_key(token), user_id, iso(now), iso(now + timedelta(days=7))),
    )
    return token


def public_user(row) -> dict:
    seconds = int(row["reading_seconds"])
    url = "/api/v1/me/avatar"
    if row["avatar_version"]:
        url += f"?v={row['avatar_version']}"
    return {
        "id": row["id"],
        "email": row["email"],
        "username": row["username"],
        "avatar_url": url,
        "created_at": row["created_at"],
        "reading_seconds": seconds,
        "rank": rank_for(seconds),
        "reading_label": reading_label(seconds),
        "coin_balance": int(row["coin_balance"]),
        "must_change_password": bool(row["must_change_password"]),
    }


def redirect_for(row) -> str:
    return "/account/password" if row["must_change_password"] else "/console"


def fresh_user(user_id: int):
    return one(g.db, "SELECT * FROM users WHERE id = ?", (user_id,))


def charge_coins(user_id: int, amount: int) -> int | None:
    """原子扣款：并发下不透支。余额不足返回 None，否则返回扣后余额。"""
    cursor = g.db.execute(
        "UPDATE users SET coin_balance = coin_balance - ? WHERE id = ? AND coin_balance >= ?",
        (amount, user_id, amount),
    )
    if cursor.rowcount != 1:
        return None
    return int(one(g.db, "SELECT coin_balance AS b FROM users WHERE id = ?", (user_id,))["b"])


def grant_coins(user_id: int, amount: int) -> int:
    g.db.execute("UPDATE users SET coin_balance = coin_balance + ? WHERE id = ?", (amount, user_id))
    return int(one(g.db, "SELECT coin_balance AS b FROM users WHERE id = ?", (user_id,))["b"])


def can_see(book, user_id: int) -> bool:
    return bool(book) and (book["visibility"] == "public" or book["owner_user_id"] == user_id)


def load_book(book_id: int):
    return one(g.db, "SELECT * FROM books WHERE id = ?", (book_id,))


def progress_row(user_id: int, book_id: int):
    return one(
        g.db,
        "SELECT * FROM reading_progress WHERE user_id = ? AND book_id = ?",
        (user_id, book_id),
    )


def is_favorited(user_id: int, book_id: int) -> bool:
    return one(
        g.db,
        "SELECT 1 AS n FROM shelf_items WHERE user_id = ? AND book_id = ?",
        (user_id, book_id),
    ) is not None


def book_card(book, user_id: int) -> dict:
    progress = progress_row(user_id, book["id"])
    return {
        "id": book["id"],
        "title": book["title"],
        "author": book["author"],
        "cover_url": f"/api/v1/books/{book['id']}/cover",
        "has_cover_image": bool(book["cover_path"]),
        "visibility": book["visibility"],
        "format": book["format"],
        "tags": json.loads(book["tags_json"] or "[]"),
        "word_count": int(book["word_count"]),
        "chapter_count": int(book["chapter_count"]),
        "last_read_at": progress["last_read_at"] if progress else None,
        "favorited": is_favorited(user_id, book["id"]),
        "progress_ratio": float(progress["progress_ratio"]) if progress else 0,
    }


def consume_captcha(purpose: str, captcha_id, answer_raw):
    answer = parse_captcha_answer(answer_raw)
    now = iso(utcnow())
    cursor = g.db.execute(
        "UPDATE captchas SET consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
        (now, captcha_id if isinstance(captcha_id, str) else ""),
    )
    if cursor.rowcount != 1:
        return fail("CAPTCHA_WRONG")
    row = one(g.db, "SELECT purpose, answer, expires_at FROM captchas WHERE id = ?", (captcha_id,))
    if row["expires_at"] < now:
        return fail("CAPTCHA_EXPIRED")
    if row["purpose"] != purpose or answer is None or int(row["answer"]) != answer:
        return fail("CAPTCHA_WRONG")
    return None


def theme_by_id(theme_id: int):
    return one(g.db, "SELECT * FROM themes WHERE id = ?", (theme_id,))


def theme_unlocked(theme, user_id: int) -> bool:
    if theme["kind"] == "custom":
        return theme["owner_user_id"] == user_id
    if int(theme["price_coins"]) == 0:
        return True
    return (
        one(
            g.db,
            "SELECT 1 AS n FROM user_theme_unlocks WHERE user_id = ? AND theme_id = ?",
            (user_id, theme["id"]),
        )
        is not None
    )


def theme_payload(theme, user) -> dict:
    settings = settings_of(user["settings_json"])
    return {
        "id": theme["id"],
        "code": theme["code"],
        "name": theme["name"],
        "kind": theme["kind"],
        "background": theme["background"],
        "text_color": theme["text_color"],
        "font_family": theme["font_family"],
        "price_coins": int(theme["price_coins"]),
        "unlocked": theme_unlocked(theme, user["id"]),
        "applied": settings["theme_id"] == theme["id"],
        "preview_text": "永夜有光",
    }


def font_installed(code: str) -> bool:
    for folder in font_dirs():
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.is_file() and path.stem.split("-subset")[0] == code and path.stat().st_size > 0:
                return True
            if path.is_file() and path.name.startswith(code + ".") and path.stat().st_size > 0:
                return True
    return False


def apply_theme(user, theme) -> None:
    settings = settings_of(user["settings_json"])
    settings["theme_id"] = theme["id"]
    g.db.execute(
        "UPDATE users SET settings_json = ? WHERE id = ?",
        (json.dumps(settings, ensure_ascii=False), user["id"]),
    )
