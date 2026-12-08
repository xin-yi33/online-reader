"""进度、心跳、书签与划线。"""

from __future__ import annotations

from ..webkit import *


def register(app: Flask) -> None:
    @app.get("/api/v1/progress/<int:book_id>")
    def get_progress(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        row = progress_row(g.user["id"], book_id)
        if row is None:
            return ok(
                {
                    "book_id": book_id,
                    "chapter_id": None,
                    "offset": 0,
                    "progress_ratio": 0,
                    "last_read_at": None,
                }
            )
        return ok(progress_payload(row))

    @app.put("/api/v1/progress/<int:book_id>")
    def put_progress(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        payload = request.get_json(silent=True) or {}
        try:
            chapter_id = int(payload.get("chapter_id"))
            offset = int(payload.get("offset"))
        except (TypeError, ValueError):
            return fail("VALIDATION", message="阅读位置不正确")
        chapter = one(g.db, "SELECT * FROM chapters WHERE id = ? AND book_id = ?", (chapter_id, book_id))
        if chapter is None or offset < 0 or offset > code_len(chapter["content"]):
            return fail("VALIDATION", message="阅读位置不正确")
        previous = progress_row(g.user["id"], book_id)
        chapters = many(
            g.db,
            "SELECT word_count, chapter_index FROM chapters WHERE book_id = ? ORDER BY chapter_index",
            (book_id,),
        )
        prior = sum(int(item["word_count"]) for item in chapters if item["chapter_index"] < chapter["chapter_index"])
        total = int(book["word_count"]) or 1
        ratio = (prior + offset) / total
        now = iso(utcnow())
        if previous is None:
            g.db.execute(
                """
                INSERT INTO reading_progress
                  (user_id, book_id, chapter_id, offset_value, progress_ratio, last_read_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (g.user["id"], book_id, chapter_id, offset, ratio, now),
            )
            g.db.execute(
                "UPDATE books SET read_user_count = read_user_count + 1 WHERE id = ?",
                (book_id,),
            )
        else:
            g.db.execute(
                """
                UPDATE reading_progress
                SET chapter_id = ?, offset_value = ?, progress_ratio = ?, last_read_at = ?
                WHERE user_id = ? AND book_id = ?
                """,
                (chapter_id, offset, ratio, now, g.user["id"], book_id),
            )
        g.db.commit()
        return ok(progress_payload(progress_row(g.user["id"], book_id)))

    def progress_payload(row) -> dict:
        return {
            "book_id": row["book_id"],
            "chapter_id": row["chapter_id"],
            "offset": int(row["offset_value"]),
            "progress_ratio": float(row["progress_ratio"]),
            "last_read_at": row["last_read_at"],
        }

    @app.post("/api/v1/reading/heartbeat")
    def heartbeat():
        denied = require_user()
        if denied:
            return denied
        payload = request.get_json(silent=True) or {}
        try:
            book_id = int(payload.get("book_id"))
            delta = int(payload.get("client_delta_seconds"))
        except (TypeError, ValueError):
            return fail("VALIDATION", message="心跳参数不正确")
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        flags = [payload.get("visible"), payload.get("focused"), payload.get("active_within_60s")]
        counted = 0
        now = utcnow()
        if all(flag is True for flag in flags):
            progress = progress_row(g.user["id"], book_id)
            last_read = parse_iso(progress["last_read_at"]) if progress else None
            fresh = last_read is not None and (now - last_read).total_seconds() <= 120
            if fresh:
                # 25s 间隔放进 UPDATE 条件里：并发心跳只有一个能通过，不会双倍计时
                counted = min(60, max(1, delta))
                cutoff = iso(now - timedelta(seconds=25))
                cursor = g.db.execute(
                    """
                    UPDATE users SET reading_seconds = reading_seconds + ?, last_heartbeat_at = ?
                    WHERE id = ? AND (last_heartbeat_at IS NULL OR last_heartbeat_at <= ?)
                    """,
                    (counted, iso(now), g.user["id"], cutoff),
                )
                if cursor.rowcount == 1:
                    g.db.commit()
                    g.user = fresh_user(g.user["id"])
                else:
                    counted = 0
        seconds = int(g.user["reading_seconds"])
        return ok(
            {
                "counted_seconds": counted,
                "reading_seconds": seconds,
                "rank": rank_for(seconds),
                "reading_label": reading_label(seconds),
            }
        )

    @app.get("/api/v1/books/<int:book_id>/bookmarks")
    def list_bookmarks(book_id: int):
        denied = require_user()
        if denied:
            return denied
        if not can_see(load_book(book_id), g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        rows = many(
            g.db,
            """
            SELECT * FROM bookmarks WHERE user_id = ? AND book_id = ? ORDER BY created_at, id
            """,
            (g.user["id"], book_id),
        )
        return ok({"items": [bookmark_payload(row) for row in rows]})

    @app.post("/api/v1/books/<int:book_id>/bookmarks")
    def add_bookmark(book_id: int):
        denied = require_user()
        if denied:
            return denied
        if not can_see(load_book(book_id), g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        payload = request.get_json(silent=True) or {}
        try:
            chapter_id = int(payload.get("chapter_id"))
            offset = int(payload.get("offset"))
        except (TypeError, ValueError):
            return fail("VALIDATION", message="阅读位置不正确")
        chapter = one(g.db, "SELECT * FROM chapters WHERE id = ? AND book_id = ?", (chapter_id, book_id))
        if chapter is None or offset < 0 or offset > code_len(chapter["content"]):
            return fail("VALIDATION", message="阅读位置不正确")
        existing = one(
            g.db,
            """
            SELECT * FROM bookmarks
            WHERE user_id = ? AND book_id = ? AND chapter_id = ? AND offset_value = ?
            """,
            (g.user["id"], book_id, chapter_id, offset),
        )
        if existing:
            return ok(bookmark_payload(existing))
        now = iso(utcnow())
        cursor = g.db.execute(
            """
            INSERT INTO bookmarks (user_id, book_id, chapter_id, offset_value, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (g.user["id"], book_id, chapter_id, offset, now),
        )
        g.db.commit()
        created = one(g.db, "SELECT * FROM bookmarks WHERE id = ?", (g.db.last_id(cursor),))
        return ok(bookmark_payload(created), 201)

    def bookmark_payload(row) -> dict:
        return {
            "id": row["id"],
            "book_id": row["book_id"],
            "chapter_id": row["chapter_id"],
            "offset": int(row["offset_value"]),
            "created_at": row["created_at"],
        }

    @app.delete("/api/v1/bookmarks/<int:bookmark_id>")
    def delete_bookmark(bookmark_id: int):
        denied = require_user()
        if denied:
            return denied
        row = one(g.db, "SELECT * FROM bookmarks WHERE id = ? AND user_id = ?", (bookmark_id, g.user["id"]))
        if row is None:
            return fail("NOT_FOUND")
        g.db.execute("DELETE FROM bookmarks WHERE id = ?", (bookmark_id,))
        g.db.commit()
        return ok({"deleted": True})

    @app.get("/api/v1/books/<int:book_id>/highlights")
    def list_highlights(book_id: int):
        denied = require_user()
        if denied:
            return denied
        if not can_see(load_book(book_id), g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        rows = many(
            g.db,
            "SELECT * FROM highlights WHERE user_id = ? AND book_id = ? ORDER BY created_at, id",
            (g.user["id"], book_id),
        )
        return ok({"items": [highlight_payload(row) for row in rows]})

    @app.post("/api/v1/books/<int:book_id>/highlights")
    def add_highlight(book_id: int):
        denied = require_user()
        if denied:
            return denied
        if not can_see(load_book(book_id), g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        payload = request.get_json(silent=True) or {}
        note = payload.get("note") if isinstance(payload.get("note"), str) else ""
        if code_len(note) > 200:
            return fail("VALIDATION", message="笔记过长")
        try:
            chapter_id = int(payload.get("chapter_id"))
            start = int(payload.get("start_offset"))
            end = int(payload.get("end_offset"))
        except (TypeError, ValueError):
            return fail("VALIDATION", message="划线位置不正确")
        chapter = one(g.db, "SELECT * FROM chapters WHERE id = ? AND book_id = ?", (chapter_id, book_id))
        length = code_len(chapter["content"]) if chapter else -1
        if chapter is None or not (0 <= start < end <= length):
            return fail("VALIDATION", message="划线位置不正确")
        now = iso(utcnow())
        cursor = g.db.execute(
            """
            INSERT INTO highlights
              (user_id, book_id, chapter_id, start_offset, end_offset, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (g.user["id"], book_id, chapter_id, start, end, note, now),
        )
        g.db.commit()
        created = one(g.db, "SELECT * FROM highlights WHERE id = ?", (g.db.last_id(cursor),))
        return ok(highlight_payload(created), 201)

    def highlight_payload(row) -> dict:
        return {
            "id": row["id"],
            "book_id": row["book_id"],
            "chapter_id": row["chapter_id"],
            "start_offset": int(row["start_offset"]),
            "end_offset": int(row["end_offset"]),
            "note": row["note"],
            "created_at": row["created_at"],
        }

    @app.delete("/api/v1/highlights/<int:highlight_id>")
    def delete_highlight(highlight_id: int):
        denied = require_user()
        if denied:
            return denied
        row = one(g.db, "SELECT * FROM highlights WHERE id = ? AND user_id = ?", (highlight_id, g.user["id"]))
        if row is None:
            return fail("NOT_FOUND")
        g.db.execute("DELETE FROM highlights WHERE id = ?", (highlight_id,))
        g.db.commit()
        return ok({"deleted": True})
