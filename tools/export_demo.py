#!/usr/bin/env python3
"""把本地 SQLite 书库导出成 GitHub Pages 静态演示数据。

先把 data/reader.db（含 -wal/-shm）拷到临时目录的快照里，再对快照只读查询：
原库一个字节都不改，也不往 data/ 写任何文件（跑着的 Flask 服务可以照常用库）。
输出到 frontend/public/demo/。

产物结构：

    frontend/public/demo/
      meta.json                 书目卡片、主题、演示用户、钱包套餐、字体、榜单
      books/<id>.json           一本书的全部章节（单章正文截断到 12000 字符并标记）
      covers/<id>.<ext>         cover_path 指向的真实封面（没有就不生成）
      placeholder-cover.png     无封面书籍的占位封面（对齐后端 gray_cover 的观感）
      avatar.png                演示用户头像占位图（后端没有头像时也是这张）

用法：

    python tools/export_demo.py                       # 默认 12 本 / 单章 12000 字符 / 30MB 预算
    python tools/export_demo.py --max-books 10
    python tools/export_demo.py --max-chars 8000 --budget-mb 20
    python tools/export_demo.py --db data/reader.db --out frontend/public/demo

幂等：每次运行先清空输出目录再重建，可反复重跑；不会修改数据库。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import struct
import sys
import tempfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# 只读常量：不要往 reader/ 里写 __pycache__，这个脚本对 reader/ 保持零写入
sys.dont_write_bytecode = True

from reader.core import (  # noqa: E402  (项目自身的常量，避免前端字段漂移)
    DEFAULT_SETTINGS,
    FONT_CODES,
    FONT_NAMES,
    PACKAGES,
    RANKS,
    rank_for,
)

DEMO_EMAIL = "test@example.com"
PRIORITY_BOOK_IDS = (67, 91, 5)  # 已有阅读进度的书优先，保证演示能"继续阅读"
DEFAULT_MAX_BOOKS = 12
DEFAULT_MAX_CHAPTER_CHARS = 12_000
DEFAULT_BUDGET_MB = 30.0
MIN_CHAPTERS = 1
PAGE_SIZE = 20

TRUNCATE_NOTICE = "\n\n〔静态演示版节选：本章正文已截断，完整内容请在本地运行后端查看〕"


# ---------------------------------------------------------------- 基础设施


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.2f} MB"


def open_snapshot(path: Path) -> tuple[sqlite3.Connection, Path]:
    """把库（含 WAL/SHM）拷到临时目录再读：原库一个字节都不碰，连 -shm 都不改。

    直接对 data/reader.db 开只读连接时，SQLite 仍可能写 WAL 辅助文件；
    书库可能是正在跑的 Flask 服务用的活跃库，所以用副本更稳。
    """
    if not path.is_file():
        raise SystemExit(f"找不到数据库：{path}")
    temp_dir = Path(tempfile.mkdtemp(prefix="reader-demo-snapshot-"))
    target = temp_dir / path.name
    shutil.copy2(path, target)
    for suffix in ("-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.is_file():
            shutil.copy2(side, temp_dir / (target.name + suffix))
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = 1")
    return conn, temp_dir


def many(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict | None:
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row is not None else None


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


def write_json(path: Path, payload: object) -> int:
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    data = text.encode("utf-8")
    path.write_bytes(data)
    return len(data)


# ---------------------------------------------------------------- 占位图（纯标准库 PNG）


def png_bytes(width: int, height: int, rgb: tuple[int, int, int], spine: tuple[int, int, int] | None = None) -> bytes:
    """生成一张纯色 PNG；给了 spine 就在左侧画一条书脊阴影。"""
    spine_width = max(1, width // 14) if spine else 0
    base_row = bytes(rgb) * (width - spine_width)
    spine_row = bytes(spine) * spine_width if spine else b""
    raw = bytearray()
    for _ in range(height):
        raw.append(0)  # filter: none
        raw.extend(spine_row)
        raw.extend(base_row)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


# ---------------------------------------------------------------- 选书


def pick_books(conn: sqlite3.Connection, user_id: int, limit: int) -> list[dict]:
    """优先选有阅读进度/书架的书，然后按"章节数适中、正文完整、体积小"补齐。"""
    stats = many(
        conn,
        """
        SELECT b.*, COUNT(c.id) AS real_chapters,
               COALESCE(SUM(LENGTH(c.content)), 0) AS chars,
               COALESCE(SUM(CASE WHEN LENGTH(TRIM(c.content)) = 0 THEN 1 ELSE 0 END), 0) AS empty_chapters
        FROM books b
        JOIN chapters c ON c.book_id = b.id
        GROUP BY b.id
        """,
    )
    by_id = {row["id"]: row for row in stats}

    progress_ids = [
        row["book_id"]
        for row in many(conn, "SELECT book_id FROM reading_progress WHERE user_id = ? ORDER BY last_read_at DESC", (user_id,))
    ]
    shelf_ids = [row["book_id"] for row in many(conn, "SELECT book_id FROM shelf_items WHERE user_id = ? ORDER BY created_at DESC", (user_id,))]

    wanted: list[int] = []

    def push(book_id: int | None) -> None:
        if book_id is None or book_id in wanted:
            return
        row = by_id.get(book_id)
        if row is None:
            return
        if row["real_chapters"] < MIN_CHAPTERS or int(row["empty_chapters"]) == row["real_chapters"]:
            return
        wanted.append(book_id)

    for book_id in [*progress_ids, *PRIORITY_BOOK_IDS, *shelf_ids]:
        push(book_id)

    # 其余候选：章节数 3~20、正文完整、体积从小到大，保证能翻章又不是超长巨著
    candidates = [
        row
        for row in stats
        if row["real_chapters"] >= 3
        and row["real_chapters"] <= 20
        and int(row["empty_chapters"]) == 0
        and row["id"] not in wanted
    ]
    candidates.sort(key=lambda row: (int(row["chars"]), int(row["id"])))
    for row in candidates:
        if len(wanted) >= limit:
            break
        push(row["id"])

    # 还没凑够就放宽到任意正文完整的书
    if len(wanted) < limit:
        rest = [row for row in stats if row["id"] not in wanted and int(row["empty_chapters"]) < row["real_chapters"]]
        rest.sort(key=lambda row: (int(row["chars"]), int(row["id"])))
        for row in rest:
            if len(wanted) >= limit:
                break
            push(row["id"])

    return [by_id[book_id] for book_id in wanted]


# ---------------------------------------------------------------- 导出单本书


def export_book(
    conn: sqlite3.Connection,
    row: dict,
    out_dir: Path,
    max_chars: int,
) -> tuple[dict, dict, int]:
    """返回 (meta 里的书目卡片, books/<id>.json 的载荷, 字节数)。"""
    chapters = many(
        conn,
        "SELECT id, chapter_index, title, content, word_count FROM chapters WHERE book_id = ? ORDER BY chapter_index",
        (row["id"],),
    )
    exported_chapters = []
    truncated_count = 0
    for chapter in chapters:
        content = chapter["content"] or ""
        truncated = False
        if max_chars and len(content) > max_chars:
            content = content[:max_chars].rstrip() + TRUNCATE_NOTICE
            truncated = True
            truncated_count += 1
        exported_chapters.append(
            {
                "id": chapter["id"],
                "index": chapter["chapter_index"],
                "title": chapter["title"],
                "word_count": len(content),
                "content": content,
                "truncated": truncated,
            }
        )

    demo_word_count = sum(item["word_count"] for item in exported_chapters)

    cover_rel = None
    has_cover = False
    cover_path = row.get("cover_path")
    if cover_path:
        source = Path(cover_path)
        if source.is_file() and source.stat().st_size <= 2 * 1024 * 1024:
            suffix = source.suffix.lower() or ".png"
            target = out_dir / "covers" / f"{row['id']}{suffix}"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            cover_rel = f"covers/{row['id']}{suffix}"
            has_cover = True

    tags = json.loads(row["tags_json"] or "[]")

    card = {
        "id": row["id"],
        "title": row["title"],
        "author": row["author"],
        "cover": cover_rel,
        "has_cover_image": has_cover,
        "visibility": row["visibility"],
        "format": row["format"],
        "tags": tags,
        "word_count": demo_word_count,
        "chapter_count": len(exported_chapters),
        "file_size": int(row["file_size"]),
        "heat": int(row["heat"]),
        "read_user_count": int(row["read_user_count"]),
        "owner_user_id": int(row["owner_user_id"]),
        "source_word_count": int(row["word_count"]),
        "truncated_chapters": truncated_count,
    }

    payload = {
        "book": {
            "id": row["id"],
            "title": row["title"],
            "author": row["author"],
            "tags": tags,
            "visibility": row["visibility"],
            "format": row["format"],
            "created_at": row["created_at"],
            "description": "",
            "source_word_count": int(row["word_count"]),
            "word_count": demo_word_count,
            "chapter_count": len(exported_chapters),
        },
        "chapters": exported_chapters,
    }

    target = out_dir / "books" / f"{row['id']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    size = write_json(target, payload)
    return card, payload, size


# ---------------------------------------------------------------- 主题 / 用户


def theme_payload(theme: dict, settings: dict, unlocked_ids: set[int]) -> dict:
    price = int(theme["price_coins"])
    unlocked = theme["kind"] == "custom" or price == 0 or int(theme["id"]) in unlocked_ids
    return {
        "id": int(theme["id"]),
        "code": theme["code"],
        "name": theme["name"],
        "kind": theme["kind"],
        "background": theme["background"],
        "text_color": theme["text_color"],
        "font_family": theme["font_family"],
        "price_coins": price,
        "unlocked": unlocked,
        "applied": int(settings["theme_id"]) == int(theme["id"]),
        "preview_text": "永夜有光",
    }


def fonts_payload() -> list[dict]:
    folder = ROOT / "frontend" / "public" / "fonts"
    files = [item.name for item in folder.iterdir() if item.is_file()] if folder.is_dir() else []
    items = []
    for code in FONT_CODES:
        installed = any(
            name.startswith(code + ".") or name.split("-subset")[0].startswith(code) for name in files
        )
        items.append({"code": code, "name": FONT_NAMES[code], "installed": installed})
    return items


def build_meta(
    conn: sqlite3.Connection,
    user: dict,
    cards: list[dict],
    settings: dict,
    exported_ids: list[int],
    demo_shelf: list[int],
) -> dict:
    unlocks = {int(row["theme_id"]) for row in many(conn, "SELECT theme_id FROM user_theme_unlocks WHERE user_id = ?", (user["id"],))}
    themes = many(conn, "SELECT * FROM themes WHERE kind = 'preset' OR owner_user_id = ? ORDER BY id", (user["id"],))
    progress = [
        {
            "book_id": int(row["book_id"]),
            "chapter_id": row["chapter_id"],
            "offset": int(row["offset_value"]),
            "progress_ratio": float(row["progress_ratio"]),
            "last_read_at": row["last_read_at"],
        }
        for row in many(conn, "SELECT * FROM reading_progress WHERE user_id = ? ORDER BY last_read_at DESC", (user["id"],))
        if int(row["book_id"]) in exported_ids
    ]
    bookmarks = [
        {"id": int(row["id"]), "book_id": int(row["book_id"]), "chapter_id": row["chapter_id"], "offset": int(row["offset_value"]), "created_at": row["created_at"]}
        for row in many(conn, "SELECT * FROM bookmarks WHERE user_id = ? ORDER BY id", (user["id"],))
        if int(row["book_id"]) in exported_ids
    ]
    highlights = [
        {
            "id": int(row["id"]),
            "book_id": int(row["book_id"]),
            "chapter_id": row["chapter_id"],
            "start_offset": int(row["start_offset"]),
            "end_offset": int(row["end_offset"]),
            "note": row["note"],
            "created_at": row["created_at"],
        }
        for row in many(conn, "SELECT * FROM highlights WHERE user_id = ? ORDER BY id", (user["id"],))
        if int(row["book_id"]) in exported_ids
    ]
    ledger = [
        {
            "id": int(row["id"]),
            "delta": int(row["delta"]),
            "balance_after": int(row["balance_after"]),
            "reason": row["reason"],
            "ref_id": row["ref_id"],
            "created_at": row["created_at"],
        }
        for row in many(conn, "SELECT * FROM coin_ledger WHERE user_id = ? ORDER BY created_at DESC, id DESC", (user["id"],))
    ]
    seconds = int(user["reading_seconds"])
    return {
        "format": "reader-demo/1",
        "demo": True,
        "generated_at": iso(datetime.now(timezone.utc)),
        "page_size": PAGE_SIZE,
        "truncation": {
            "max_chars": None,  # 由调用方填
            "notice": TRUNCATE_NOTICE.strip(),
        },
        "user": {
            "id": int(user["id"]),
            "email": user["email"],
            "username": user["username"],
            "created_at": user["created_at"],
            "reading_seconds": seconds,
            "rank": rank_for(seconds),
            "coin_balance": int(user["coin_balance"]),
            "avatar": None,  # 库里没有头像文件，前端用 avatar.png 占位
            "settings": settings,
            "shelf": [int(row["book_id"]) for row in many(conn, "SELECT book_id FROM shelf_items WHERE user_id = ? ORDER BY created_at DESC", (user["id"],))],
            "demo_shelf": demo_shelf,
            "progress": progress,
            "theme_unlocks": sorted(unlocks),
            "bookmarks": bookmarks,
            "highlights": highlights,
            "ledger": ledger,
        },
        "books": cards,
        "themes": [theme_payload(theme, settings, unlocks) for theme in themes],
        "packages": [dict(item) for item in PACKAGES],
        "fonts": fonts_payload(),
        "ranks": [dict(item) for item in RANKS],
        "wallet": {"coin_balance": int(user["coin_balance"]), "demo_notice": "演示充值，不会产生真实支付"},
    }


# ---------------------------------------------------------------- 主流程


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导出 GitHub Pages 静态演示数据")
    parser.add_argument("--db", default=str(ROOT / "data" / "reader.db"), help="SQLite 数据库路径（只读）")
    parser.add_argument("--out", default=str(ROOT / "frontend" / "public" / "demo"), help="输出目录")
    parser.add_argument("--max-books", type=int, default=DEFAULT_MAX_BOOKS, help="最多导出多少本书")
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHAPTER_CHARS, help="单章正文字符上限")
    parser.add_argument("--budget-mb", type=float, default=DEFAULT_BUDGET_MB, help="输出目录体积预算（MB）")
    parser.add_argument("--email", default=DEMO_EMAIL, help="作为演示用户的邮箱")
    args = parser.parse_args(argv)

    db_path = Path(args.db).resolve()
    out_dir = Path(args.out).resolve()
    data_dir = (ROOT / "data").resolve()
    if out_dir == data_dir or data_dir in out_dir.parents:
        raise SystemExit("输出目录不能落在 data/ 下")
    budget = int(args.budget_mb * 1024 * 1024)

    conn, snapshot_dir = open_snapshot(db_path)
    try:
        user = one(conn, "SELECT * FROM users WHERE email = ?", (args.email,))
        if user is None:
            raise SystemExit(f"数据库里没有演示用户 {args.email}")

        limit = max(1, args.max_books)
        picked = pick_books(conn, int(user["id"]), limit)

        # 幂等：清空后重建，只留下本脚本自己的产物
        if out_dir.exists():
            shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True)
        (out_dir / "books").mkdir()
        (out_dir / "covers").mkdir()

        (out_dir / "placeholder-cover.png").write_bytes(png_bytes(300, 400, (139, 139, 139), spine=(104, 104, 104)))
        (out_dir / "avatar.png").write_bytes(png_bytes(128, 128, (154, 154, 154)))

        cards: list[dict] = []
        book_bytes: dict[int, int] = {}
        book_chapters: dict[int, int] = {}
        book_truncated: dict[int, int] = {}
        for row in picked:
            card, payload, size = export_book(conn, row, out_dir, args.max_chars)
            cards.append(card)
            book_bytes[card["id"]] = size
            book_chapters[card["id"]] = len(payload["chapters"])
            book_truncated[card["id"]] = card["truncated_chapters"]

        # 体积超预算就从后往前砍书（优先保留已有进度的书），再重写 meta
        dropped: list[int] = []
        fixed = {row["id"] for row in picked[: min(len(picked), 3)]}
        meta_bytes = 0
        while True:
            total = sum(book_bytes.values()) + meta_bytes + 2 * 2048  # meta + 两张占位图估算
            if total <= budget or len(cards) <= 1:
                break
            victim = None
            for card in reversed(cards):
                if card["id"] not in fixed:
                    victim = card
                    break
            if victim is None:
                victim = cards[-1]
            (out_dir / "books" / f"{victim['id']}.json").unlink(missing_ok=True)
            cards.remove(victim)
            dropped.append(victim["id"])
            book_bytes.pop(victim["id"], None)

        exported_ids = [card["id"] for card in cards]
        settings = settings_of(user["settings_json"])
        demo_shelf = exported_ids[: min(len(exported_ids), 8)]

        def shelf_ids(cards_: list[dict], ids: list[int]) -> list[int]:
            valid = {card["id"] for card in cards_}
            return [book_id for book_id in ids if book_id in valid]

        demo_shelf = shelf_ids(cards, demo_shelf)
        meta = build_meta(conn, user, cards, settings, set(exported_ids), demo_shelf)
        meta["truncation"]["max_chars"] = args.max_chars
        meta["counts"] = {
            "books": len(cards),
            "chapters": sum(book_chapters.get(book_id, 0) for book_id in exported_ids),
            "truncated_chapters": sum(book_truncated.get(book_id, 0) for book_id in exported_ids),
            "themes": len(meta["themes"]),
            "dropped_books": dropped,
        }
        meta["demo_shelf"] = demo_shelf
        meta_bytes = write_json(out_dir / "meta.json", meta)
    finally:
        conn.close()
        shutil.rmtree(snapshot_dir, ignore_errors=True)

    # -------- 体积摘要 --------
    def dir_size(folder: Path) -> tuple[int, int]:
        files = [item for item in folder.rglob("*") if item.is_file()]
        return len(files), sum(item.stat().st_size for item in files)

    meta_size = (out_dir / "meta.json").stat().st_size
    books_count, books_size = dir_size(out_dir / "books")
    covers_count, covers_size = dir_size(out_dir / "covers")
    assets_size = sum(item.stat().st_size for item in (out_dir.glob("*.png")))
    total_size = sum(item.stat().st_size for item in out_dir.rglob("*") if item.is_file())

    print("== 演示数据导出完成 ==")
    print(f"数据库（只读）: {db_path}")
    print(f"输出目录     : {out_dir}")
    print(f"书目         : {len(exported_ids)} 本 / {meta['counts']['chapters']} 章（截断 {meta['counts']['truncated_chapters']} 章，单章上限 {args.max_chars} 字符）")
    print(f"  books/     : {books_count} 个文件，{human_size(books_size)}")
    print(f"  covers/    : {covers_count} 个文件，{human_size(covers_size)}")
    print(f"  meta.json  : {human_size(meta_size)}")
    print(f"  占位图     : {human_size(assets_size)}")
    print(f"合计         : {human_size(total_size)} / 预算 {human_size(budget)}")
    if dropped:
        print(f"超出预算丢弃 : {dropped}")
    print(f"演示书架     : {meta['demo_shelf']}")
    print(f"阅读进度     : {[item['book_id'] for item in meta['user']['progress']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
