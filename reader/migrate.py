"""库结构迁移。init_db 只建不存在的表，本脚本处理历史库：

  python -m reader.migrate              应用幂等结构（新表/索引/版本戳）
  python -m reader.migrate --rebuild-fk 旧表无 REFERENCES 时重建为带外键的表（先自动备份）
  python -m reader.migrate --split-long 把超长章在换行边界切开并重排 chapter_index（先自动备份）
  python -m reader.migrate --clean-wiki 清掉存量正文里的维基标记（页码行、魔术字、模板/内链/ref）
"""

from __future__ import annotations

import sys

from . import backup
from .books import MAX_CHAPTER_CHARS, clean_wiki_line, heading_title, split_oversize
from .core import code_len
from .db import SCHEMA_VERSION, TABLES, connect, init_db, many, one

FK_TABLES = tuple(name for name, ddl in TABLES.items() if "REFERENCES" in ddl)


def needs_fk_rebuild(conn) -> list[str]:
    todo = []
    for name in FK_TABLES:
        row = one(conn, "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (name,))
        if row and "REFERENCES" not in row["sql"].upper():
            todo.append(name)
    return todo


def rebuild_fk(conn) -> list[str]:
    """把无 REFERENCES 的旧表逐张重建为带外键的新表。外键检查最后统一跑。"""
    todo = needs_fk_rebuild(conn)
    if not todo:
        return []
    conn.raw.execute("PRAGMA foreign_keys = OFF")
    order = list(TABLES.keys())
    for name in sorted(todo, key=order.index):
        legacy = f"{name}__legacy"
        conn.raw.execute(f"ALTER TABLE {name} RENAME TO {legacy}")
        conn.raw.execute(TABLES[name].replace("IF NOT EXISTS ", ""))
        new_cols = [row[1] for row in conn.raw.execute(f"PRAGMA table_info({name})")]
        old_cols = {row[1] for row in conn.raw.execute(f"PRAGMA table_info({legacy})")}
        shared = [col for col in new_cols if col in old_cols]
        cols = ", ".join(shared)
        conn.raw.execute(f"INSERT INTO {name} ({cols}) SELECT {cols} FROM {legacy}")
        conn.raw.execute(f"DROP TABLE {legacy}")
    conn.raw.commit()
    problems = conn.raw.execute("PRAGMA foreign_key_check").fetchall()
    conn.raw.execute("PRAGMA foreign_keys = ON")
    if problems:
        print(f"警告：foreign_key_check 报告 {len(problems)} 处悬空引用。")
    return todo


def clean_wiki_chapters(conn) -> int:
    """逐章清洗维基残留；标题本身被清洗成空/页码时退回 '第N节'。"""
    rows = many(conn, "SELECT id, book_id, title, content FROM chapters")
    touched: set[int] = set()
    for row in rows:
        lines = []
        changed = False
        for line in row["content"].split("\n"):
            found = heading_title(line)
            if found == "drop":
                changed = True
                continue
            if found is not None and found != line.strip():
                # ==卷三 风雨== 这类行内章节头：去掉 == 装饰，保留标题文字，不重开章节
                lines.append(found)
                changed = True
                continue
            cleaned = clean_wiki_line(line)
            if cleaned != line:
                changed = True
            lines.append(cleaned)
        new_content = "\n".join(lines).strip()
        if not changed or new_content == row["content"]:
            continue
        if not new_content:
            new_content = "（本章为空）"
        conn.execute(
            "UPDATE chapters SET content = ?, word_count = ? WHERE id = ?",
            (new_content, code_len(new_content), row["id"]),
        )
        touched.add(row["book_id"])
    for book_id in touched:
        total = one(conn, "SELECT COALESCE(SUM(word_count), 0) AS n FROM chapters WHERE book_id = ?", (book_id,))
        conn.execute("UPDATE books SET word_count = ? WHERE id = ?", (int(total["n"]), book_id))
    conn.commit()
    return len(touched)


def split_long_chapters(conn) -> int:
    """超长章切开并重排同书 chapter_index；旧 chapter_id 上的书签/划线/进度作废。"""
    rows = many(
        conn,
        "SELECT DISTINCT book_id FROM chapters WHERE LENGTH(content) > ?",
        (MAX_CHAPTER_CHARS,),
    )
    done = 0
    for row in rows:
        book_id = row["book_id"]
        chapters = many(
            conn,
            "SELECT id, title, content FROM chapters WHERE book_id = ? ORDER BY chapter_index",
            (book_id,),
        )
        split = split_oversize([(item["title"], item["content"]) for item in chapters])
        if len(split) <= len(chapters):
            continue
        removed_ids = [item["id"] for item in chapters]
        marks = ",".join("?" for _ in removed_ids)
        conn.execute(f"DELETE FROM bookmarks WHERE chapter_id IN ({marks})", tuple(removed_ids))
        conn.execute(f"DELETE FROM highlights WHERE chapter_id IN ({marks})", tuple(removed_ids))
        conn.execute(
            f"UPDATE reading_progress SET chapter_id = NULL, offset_value = 0 WHERE chapter_id IN ({marks})",
            tuple(removed_ids),
        )
        conn.execute("DELETE FROM chapters WHERE book_id = ?", (book_id,))
        total = 0
        for index, (title, content) in enumerate(split, start=1):
            words = code_len(content)
            total += words
            conn.execute(
                "INSERT INTO chapters (book_id, chapter_index, title, content, word_count) VALUES (?, ?, ?, ?, ?)",
                (book_id, index, title[:80], content, words),
            )
        conn.execute(
            "UPDATE books SET word_count = ?, chapter_count = ? WHERE id = ?",
            (total, len(split), book_id),
        )
        done += 1
    conn.commit()
    return done


def main() -> int:
    args = set(sys.argv[1:])
    conn = connect()
    try:
        init_db(conn)
        print(f"schema version: {SCHEMA_VERSION}")
        if "--rebuild-fk" in args:
            todo = needs_fk_rebuild(conn)
            if not todo:
                print("所有表都已带外键，无需重建。")
            else:
                path = backup.run()
                print(f"已备份：{path}")
                done = rebuild_fk(conn)
                print("已重建表：" + "、".join(done))
        if "--split-long" in args:
            path = backup.run()
            print(f"已备份：{path}")
            done = split_long_chapters(conn)
            print(f"已切分 {done} 本书的超长章。")
        if "--clean-wiki" in args:
            path = backup.run()
            print(f"已备份：{path}")
            done = clean_wiki_chapters(conn)
            print(f"已清洗 {done} 本书的维基标记。")
        pending = needs_fk_rebuild(conn)
        if pending:
            print("以下表仍无外键（可用 --rebuild-fk 重建）：" + "、".join(pending))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
