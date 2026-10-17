"""书籍和账号都存在本机的 SQLite 文件里。"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import timedelta
from pathlib import Path

from .core import DEFAULT_SETTINGS, PRESET_THEMES, iso, utcnow

ROOT = Path(__file__).resolve().parent.parent
LIBRARY_ZIP = ROOT / "公版小说.zip"


def data_dir() -> Path:
    return Path(os.environ.get("READER_DATA_DIR", ROOT / "data"))


def sqlite_path() -> Path:
    return Path(os.environ.get("READER_SQLITE_PATH", data_dir() / "reader.db"))


def source_zip() -> Path:
    return Path(os.environ.get("READER_SOURCE_ZIP", ROOT / "deploy" / "online-reader-source.zip"))


def font_dirs() -> list[Path]:
    return [
        ROOT / "frontend" / "public" / "fonts",
        ROOT / "frontend" / "dist" / "fonts",
    ]


class Connection:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql: str, params: tuple | list = ()):
        return self.raw.execute(sql, tuple(params))

    def executemany(self, sql: str, rows):
        return self.raw.executemany(sql, list(rows))

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def last_id(self, cursor) -> int:
        return int(cursor.lastrowid)


def connect() -> Connection:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "files").mkdir(parents=True, exist_ok=True)
    (folder / "covers").mkdir(parents=True, exist_ok=True)
    (folder / "avatars").mkdir(parents=True, exist_ok=True)
    raw = sqlite3.connect(sqlite_path())
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    raw.execute("PRAGMA journal_mode = WAL")
    return Connection(raw)


def one(conn: Connection, sql: str, params: tuple | list = ()):
    item = conn.execute(sql, params).fetchone()
    return dict(item) if item is not None else None


def many(conn: Connection, sql: str, params: tuple | list = ()):
    return [dict(item) for item in conn.execute(sql, params).fetchall()]


SCHEMA_VERSION = 3

# 按依赖顺序排列；新库建表即带外键，旧库由 reader.migrate --rebuild-fk 重建。
TABLES: dict[str, str] = {
    "schema_migrations": """
        CREATE TABLE IF NOT EXISTS schema_migrations (
          version INTEGER PRIMARY KEY,
          applied_at TEXT NOT NULL
        )
    """,
    "users": """
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          email TEXT NOT NULL UNIQUE,
          username TEXT NOT NULL,
          password_hash TEXT NOT NULL,
          avatar_path TEXT,
          avatar_version TEXT,
          created_at TEXT NOT NULL,
          reading_seconds INTEGER NOT NULL DEFAULT 0,
          last_heartbeat_at TEXT,
          coin_balance INTEGER NOT NULL DEFAULT 0,
          must_change_password INTEGER NOT NULL DEFAULT 0,
          temp_password_expires_at TEXT,
          settings_json TEXT NOT NULL,
          login_fail_count INTEGER NOT NULL DEFAULT 0,
          login_fail_window_start TEXT,
          locked_until TEXT
        )
    """,
    "sessions": """
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          created_at TEXT NOT NULL,
          expires_at TEXT NOT NULL
        )
    """,
    "captchas": """
        CREATE TABLE IF NOT EXISTS captchas (
          id TEXT PRIMARY KEY,
          purpose TEXT NOT NULL,
          answer INTEGER NOT NULL,
          expires_at TEXT NOT NULL,
          consumed_at TEXT
        )
    """,
    "rate_events": """
        CREATE TABLE IF NOT EXISTS rate_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          bucket TEXT NOT NULL,
          created_at TEXT NOT NULL
        )
    """,
    "audit_events": """
        CREATE TABLE IF NOT EXISTS audit_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER,
          action TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          ip TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        )
    """,
    "books": """
        CREATE TABLE IF NOT EXISTS books (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          owner_user_id INTEGER NOT NULL REFERENCES users(id),
          title TEXT NOT NULL,
          author TEXT NOT NULL,
          visibility TEXT NOT NULL,
          format TEXT NOT NULL,
          file_path TEXT NOT NULL,
          file_size INTEGER NOT NULL,
          cover_path TEXT,
          tags_json TEXT NOT NULL,
          word_count INTEGER NOT NULL DEFAULT 0,
          chapter_count INTEGER NOT NULL DEFAULT 0,
          read_user_count INTEGER NOT NULL DEFAULT 0,
          heat INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL
        )
    """,
    "chapters": """
        CREATE TABLE IF NOT EXISTS chapters (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
          chapter_index INTEGER NOT NULL,
          title TEXT NOT NULL,
          content TEXT NOT NULL,
          word_count INTEGER NOT NULL,
          UNIQUE (book_id, chapter_index)
        )
    """,
    "shelf_items": """
        CREATE TABLE IF NOT EXISTS shelf_items (
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
          created_at TEXT NOT NULL,
          PRIMARY KEY (user_id, book_id)
        )
    """,
    "reading_progress": """
        CREATE TABLE IF NOT EXISTS reading_progress (
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
          chapter_id INTEGER REFERENCES chapters(id) ON DELETE SET NULL,
          offset_value INTEGER NOT NULL DEFAULT 0,
          progress_ratio REAL NOT NULL DEFAULT 0,
          last_read_at TEXT,
          PRIMARY KEY (user_id, book_id)
        )
    """,
    "bookmarks": """
        CREATE TABLE IF NOT EXISTS bookmarks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
          chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
          offset_value INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          UNIQUE (user_id, book_id, chapter_id, offset_value)
        )
    """,
    "highlights": """
        CREATE TABLE IF NOT EXISTS highlights (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
          chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
          start_offset INTEGER NOT NULL,
          end_offset INTEGER NOT NULL,
          note TEXT NOT NULL,
          created_at TEXT NOT NULL
        )
    """,
    "themes": """
        CREATE TABLE IF NOT EXISTS themes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          code TEXT,
          name TEXT NOT NULL,
          kind TEXT NOT NULL,
          owner_user_id INTEGER REFERENCES users(id),
          background TEXT NOT NULL,
          text_color TEXT NOT NULL,
          font_family TEXT NOT NULL,
          price_coins INTEGER NOT NULL DEFAULT 0,
          preview_tone TEXT NOT NULL
        )
    """,
    "user_theme_unlocks": """
        CREATE TABLE IF NOT EXISTS user_theme_unlocks (
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          theme_id INTEGER NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
          created_at TEXT NOT NULL,
          PRIMARY KEY (user_id, theme_id)
        )
    """,
    "coin_ledger": """
        CREATE TABLE IF NOT EXISTS coin_ledger (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          delta INTEGER NOT NULL,
          balance_after INTEGER NOT NULL,
          reason TEXT NOT NULL,
          ref_id TEXT,
          created_at TEXT NOT NULL
        )
    """,
    "recharge_orders": """
        CREATE TABLE IF NOT EXISTS recharge_orders (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          package_code TEXT NOT NULL,
          coins INTEGER NOT NULL,
          created_at TEXT NOT NULL
        )
    """,
    "tips": """
        CREATE TABLE IF NOT EXISTS tips (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
          coins INTEGER NOT NULL,
          created_at TEXT NOT NULL
        )
    """,
}

INDEXES: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_rate_events_bucket ON rate_events (bucket, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions (expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_events (created_at)",
    "CREATE INDEX IF NOT EXISTS idx_books_owner ON books (owner_user_id)",
    "CREATE INDEX IF NOT EXISTS idx_books_visibility ON books (visibility)",
    "CREATE INDEX IF NOT EXISTS idx_progress_read ON reading_progress (user_id, last_read_at)",
    "CREATE INDEX IF NOT EXISTS idx_bookmarks_user_book ON bookmarks (user_id, book_id)",
    "CREATE INDEX IF NOT EXISTS idx_highlights_user_book ON highlights (user_id, book_id)",
    "CREATE INDEX IF NOT EXISTS idx_coin_ledger_user ON coin_ledger (user_id, created_at)",
)

SCHEMA = ";\n".join(list(TABLES.values()) + list(INDEXES)) + ";"


def init_db(conn: Connection) -> None:
    statements = [part.strip() for part in SCHEMA.split(";") if part.strip()]
    for statement in statements:
        conn.execute(statement)
    existing = one(conn, "SELECT COUNT(*) AS n FROM themes WHERE kind = 'preset'")
    count = int(existing["n"] if existing else 0)
    if count == 0:
        now = iso(utcnow())
        for theme_id, code, name, background, text_color, price in PRESET_THEMES:
            conn.execute(
                """
                INSERT INTO themes
                  (id, code, name, kind, owner_user_id, background, text_color, font_family, price_coins, preview_tone)
                VALUES (?, ?, ?, 'preset', NULL, ?, ?, 'noto-serif-sc', ?, ?)
                """,
                (theme_id, code, name, background, text_color, price, background),
            )
    conn.execute(
        "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
        (SCHEMA_VERSION, iso(utcnow())),
    )
    # 启动顺手清理过期行：会话/验证码/限流事件只保留还在有效期内的。
    now = iso(utcnow())
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    conn.execute("DELETE FROM captchas WHERE expires_at <= ?", (now,))
    conn.execute("DELETE FROM rate_events WHERE created_at <= ?", (iso(utcnow() - timedelta(hours=2)),))
    conn.commit()


def settings_of(raw: str | None) -> dict:
    data = dict(DEFAULT_SETTINGS)
    if raw:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            loaded = {}
        if isinstance(loaded, dict):
            data.update({key: loaded.get(key, data[key]) for key in DEFAULT_SETTINGS})
    return data
