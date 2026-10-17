"""开发环境测试账号。只在 READER_ENV=development 时写入。"""

from __future__ import annotations

import json
import os
import sys

from .core import DEFAULT_SETTINGS, hash_password, iso, utcnow
from .db import connect, init_db, one


def main() -> int:
    if os.environ.get("READER_ENV") != "development":
        print("仅在 READER_ENV=development 时创建测试账号。")
        return 1
    conn = connect()
    try:
        init_db(conn)
        existing = one(conn, "SELECT id FROM users WHERE email = ?", ("test@example.com",))
        if existing:
            print("测试账号已在。")
            return 0
        conn.execute(
            """
            INSERT INTO users (email, username, password_hash, created_at, settings_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "test@example.com",
                "测试",
                hash_password("Test1234"),
                iso(utcnow()),
                json.dumps(DEFAULT_SETTINGS, ensure_ascii=False),
            ),
        )
        conn.commit()
        print("测试账号已就绪。")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
