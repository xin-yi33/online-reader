"""把公版小说.zip 导入本地书库。不把 txt 解到项目根目录。"""

from __future__ import annotations

import json
import re
import secrets
import sys
import zipfile
from pathlib import Path

from .books import decode_txt, split_txt
from .core import code_len, hash_password, iso, utcnow
from .db import LIBRARY_ZIP, connect, data_dir, init_db, one

NAME_RE = re.compile(r"^(\d+)-(.+)\.txt$", re.IGNORECASE)


def strip_header(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index < len(lines):
        look = index + 1
        while look < len(lines) and not lines[look].strip():
            look += 1
        if look < len(lines) and lines[look].strip().startswith(("来源", "说明")):
            index = look
    while index < len(lines) and (
        not lines[index].strip() or lines[index].strip().startswith(("来源", "说明"))
    ):
        index += 1
    return "\n".join(lines[index:]).strip()


def library_user(conn):
    row = one(conn, "SELECT * FROM users WHERE email = ?", ("library@example.com",))
    if row:
        return row
    conn.execute(
        """
        INSERT INTO users (email, username, password_hash, created_at, settings_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            "library@example.com",
            "公版书库",
            hash_password(secrets.token_urlsafe(24)),
            iso(utcnow()),
            json.dumps({"font_family": "noto-serif-sc", "font_size_px": 18, "line_height": 1.8, "brightness": 100, "content_width_px": 800, "page_mode": "scroll", "theme_id": 1}, ensure_ascii=False),
        ),
    )
    conn.commit()
    return one(conn, "SELECT * FROM users WHERE email = ?", ("library@example.com",))


def main() -> int:
    if not LIBRARY_ZIP.is_file():
        print("找不到公版小说.zip。")
        return 1
    conn = connect()
    try:
        init_db(conn)
        owner = library_user(conn)
        added = 0
        skipped = 0
        with zipfile.ZipFile(LIBRARY_ZIP) as archive:
            names = [name for name in archive.namelist() if name.endswith(".txt") and not name.endswith("/")]
            for name in names:
                filename = Path(name).name
                if filename.startswith("来源"):
                    continue
                matched = NAME_RE.match(filename)
                if not matched:
                    continue
                title = matched.group(2)[:80]
                existing = one(
                    conn,
                    "SELECT id FROM books WHERE owner_user_id = ? AND title = ?",
                    (owner["id"], title),
                )
                if existing:
                    skipped += 1
                    continue
                payload = archive.read(name)
                text = decode_txt(payload)
                if text is None:
                    print(f"跳过无法识别编码的文件：{filename}")
                    continue
                chapters = split_txt(strip_header(text)) or split_txt(text)
                if not chapters:
                    print(f"跳过没有正文的文件：{filename}")
                    continue
                stored = data_dir() / "files" / f"{secrets.token_hex(16)}.txt"
                stored.write_bytes(payload)
                now = iso(utcnow())
                cursor = conn.execute(
                    """
                    INSERT INTO books
                      (owner_user_id, title, author, visibility, format, file_path, file_size, cover_path,
                       tags_json, word_count, chapter_count, read_user_count, heat, created_at)
                    VALUES (?, ?, '佚名', 'public', 'txt', ?, ?, NULL, ?, 0, 0, 0, 0, ?)
                    """,
                    (owner["id"], title, str(stored), len(payload), json.dumps(["公版"], ensure_ascii=False), now),
                )
                book_id = conn.last_id(cursor)
                rows = []
                total = 0
                for index, (chapter_title, content) in enumerate(chapters, start=1):
                    words = code_len(content)
                    total += words
                    rows.append((book_id, index, chapter_title[:80], content, words))
                conn.executemany(
                    """
                    INSERT INTO chapters (book_id, chapter_index, title, content, word_count)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                conn.execute(
                    "UPDATE books SET word_count = ?, chapter_count = ? WHERE id = ?",
                    (total, len(rows), book_id),
                )
                conn.commit()
                added += 1
        print(f"已导入 {added} 本，跳过 {skipped} 本。")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
