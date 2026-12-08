"""书架、书库检索、上传、章节与封面。"""

from __future__ import annotations

from ..webkit import *


def register(app: Flask) -> None:
    @app.get("/api/v1/shelf")
    def shelf():
        denied = require_user()
        if denied:
            return denied
        page = clamp_page(request.args.get("page"))
        rows = many(
            g.db,
            """
            SELECT b.* FROM shelf_items s
            JOIN books b ON b.id = s.book_id
            LEFT JOIN reading_progress p ON p.user_id = s.user_id AND p.book_id = s.book_id
            WHERE s.user_id = ?
            ORDER BY CASE WHEN p.last_read_at IS NULL THEN 1 ELSE 0 END,
                     p.last_read_at DESC,
                     s.created_at DESC,
                     b.id DESC
            """,
            (g.user["id"],),
        )
        items = [book_card(row, g.user["id"]) for row in slice_page(rows, page)]
        return ok({"items": items, "pagination": pagination(page, len(rows))})

    @app.post("/api/v1/shelf/<int:book_id>")
    def favorite(book_id: int):
        return set_favorite(book_id, True)

    @app.delete("/api/v1/shelf/<int:book_id>")
    def unfavorite(book_id: int):
        return set_favorite(book_id, False)

    def set_favorite(book_id: int, favored: bool):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        if favored:
            if not is_favorited(g.user["id"], book_id):
                g.db.execute(
                    "INSERT INTO shelf_items (user_id, book_id, created_at) VALUES (?, ?, ?)",
                    (g.user["id"], book_id, iso(utcnow())),
                )
        else:
            g.db.execute(
                "DELETE FROM shelf_items WHERE user_id = ? AND book_id = ?",
                (g.user["id"], book_id),
            )
        g.db.commit()
        return ok({"book_id": book_id, "favorited": favored})

    @app.get("/api/v1/history")
    def history():
        denied = require_user()
        if denied:
            return denied
        page = clamp_page(request.args.get("page"))
        rows = many(
            g.db,
            """
            SELECT b.* FROM reading_progress p
            JOIN books b ON b.id = p.book_id
            WHERE p.user_id = ?
            ORDER BY p.last_read_at DESC, b.id DESC
            """,
            (g.user["id"],),
        )
        visible = [row for row in rows if can_see(row, g.user["id"])]
        items = [book_card(row, g.user["id"]) for row in slice_page(visible, page)]
        return ok({"items": items, "pagination": pagination(page, len(visible))})

    @app.get("/api/v1/books/search")
    def search_books():
        denied = require_user()
        if denied:
            return denied
        query = (request.args.get("q") or "").strip()
        if not query:
            return fail("QUERY_REQUIRED")
        if code_len(query) > 50:
            return fail("VALIDATION", message="查找词过长")
        folded = query.casefold()
        rows = many(g.db, "SELECT * FROM books")
        ranked = []
        for book in rows:
            if not can_see(book, g.user["id"]):
                continue
            title = book["title"]
            folded_title = title.casefold()
            tags = json.loads(book["tags_json"] or "[]")
            author_hit = folded in book["author"].casefold()
            tag_hit = any(folded in str(tag).casefold() for tag in tags)
            if folded_title.startswith(folded):
                rank = 0
            elif folded in folded_title:
                rank = 1
            elif is_subsequence(folded, folded_title):
                rank = 2
            elif author_hit or tag_hit:
                rank = 3
            else:
                continue
            ranked.append((rank, title, book))
        ranked.sort(key=lambda item: (item[0], item[1]))
        page = clamp_page(request.args.get("page"))
        chosen = [book_card(item[2], g.user["id"]) for item in slice_page(ranked, page)]
        return ok(
            {
                "items": chosen,
                "message": "" if ranked else "查找不到",
                "pagination": pagination(page, len(ranked)),
            }
        )

    @app.get("/api/v1/books/recommend")
    def recommend():
        denied = require_user()
        if denied:
            return denied
        since = iso(utcnow() - timedelta(days=90))
        history_rows = many(
            g.db,
            """
            SELECT b.* FROM reading_progress p
            JOIN books b ON b.id = p.book_id
            WHERE p.user_id = ? AND p.last_read_at >= ?
            ORDER BY p.last_read_at DESC
            LIMIT 50
            """,
            (g.user["id"], since),
        )
        authors = {row["author"] for row in history_rows}
        tags_seen = set()
        for row in history_rows:
            tags_seen.update(json.loads(row["tags_json"] or "[]"))
        favored = {
            row["book_id"]
            for row in many(g.db, "SELECT book_id FROM shelf_items WHERE user_id = ?", (g.user["id"],))
        }
        candidates = [
            row
            for row in many(g.db, "SELECT * FROM books WHERE visibility = 'public'")
            if row["id"] not in favored and row["owner_user_id"] != g.user["id"]
        ]
        scored = []
        now = utcnow()
        for book in candidates:
            tags = json.loads(book["tags_json"] or "[]")
            if history_rows:
                genre = len(set(tags) & tags_seen) / max(len(tags), 1)
                author_score = 1 if book["author"] in authors else 0
                heat_score = min((int(book["read_user_count"]) + int(book["heat"]) / 100) / 100, 1)
                created = parse_iso(book["created_at"]) or now
                days = max((now - created).days, 0)
                fresh = 1 - min(days, 365) / 365
                total = 0.4 * genre + 0.3 * author_score + 0.2 * heat_score + 0.1 * fresh
                if author_score == 1:
                    reason = "与你读过的作者相同"
                elif genre > 0:
                    reason = "与你读过的题材相近"
                else:
                    reason = "综合热度与新书"
                scored.append((float(f"{total:.2f}"), int(book["read_user_count"]), int(book["id"]), reason, book))
            else:
                scored.append((0, int(book["read_user_count"]), book["created_at"], "近期较多人打开", book))
        if history_rows:
            scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        else:
            scored.sort(key=lambda item: (item[1], item[2]), reverse=True)
        page = clamp_page(request.args.get("page"))
        items = []
        for item in slice_page(scored, page):
            card = book_card(item[4], g.user["id"])
            card["score"] = item[0] if history_rows else 0
            card["reason"] = item[3]
            items.append(card)
        return ok({"items": items, "pagination": pagination(page, len(scored))})

    @app.get("/api/v1/books/mine")
    def mine():
        denied = require_user()
        if denied:
            return denied
        page = clamp_page(request.args.get("page"))
        rows = many(
            g.db,
            "SELECT * FROM books WHERE owner_user_id = ? ORDER BY created_at DESC, id DESC",
            (g.user["id"],),
        )
        return ok(
            {
                "items": [book_card(row, g.user["id"]) for row in slice_page(rows, page)],
                "pagination": pagination(page, len(rows)),
            }
        )

    @app.get("/api/v1/downloads")
    def downloads():
        denied = require_user()
        if denied:
            return denied
        rows = many(g.db, "SELECT * FROM books")
        chosen = []
        for book in rows:
            if book["owner_user_id"] == g.user["id"] or book["visibility"] == "public" or is_favorited(g.user["id"], book["id"]):
                if can_see(book, g.user["id"]):
                    chosen.append(book_card(book, g.user["id"]) | {"file_size": book["file_size"], "download_url": f"/api/v1/books/{book['id']}/download"})
        with_time = [item for item in chosen if item["last_read_at"]]
        without = [item for item in chosen if not item["last_read_at"]]
        with_time.sort(key=lambda item: item["last_read_at"], reverse=True)
        without.sort(key=lambda item: item["title"])
        ordered = with_time + without
        page = clamp_page(request.args.get("page"))
        return ok({"items": slice_page(ordered, page), "pagination": pagination(page, len(ordered))})

    @app.post("/api/v1/books")
    def upload_book():
        denied = require_user()
        if denied:
            return denied
        # 串行化"查配额再写入"：并发两个上传不能一起越过配额线
        if not hold_lock(f"upload:{g.user['id']}", ttl_ms=60_000):
            return fail("RATE_LIMITED", message="有上传正在进行，请完成后再试")
        if request.form.get("rights_confirmed") != "true":
            return fail("RIGHTS_REQUIRED")
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return fail("FILE_TYPE")
        filename = Path(upload.filename).name
        payload = upload.read()
        if len(payload) > bookfiles.MAX_BOOK_BYTES:
            return fail("FILE_TOO_LARGE")
        suffix = Path(filename).suffix.lower()
        if suffix not in {".txt", ".epub"}:
            return fail("FILE_TYPE")
        usage = one(
            g.db,
            "SELECT COUNT(*) AS n, COALESCE(SUM(file_size), 0) AS s FROM books WHERE owner_user_id = ?",
            (g.user["id"],),
        )
        if int(usage["n"]) >= config.upload_quota_books() or int(usage["s"]) + len(payload) > config.upload_quota_bytes():
            return fail("QUOTA_EXCEEDED")
        try:
            if bookfiles.looks_like_txt(payload, filename):
                text = bookfiles.decode_txt(payload)
                if text is None:
                    return fail("ENCODING")
                chapters = bookfiles.split_txt(text)
                book_format = "txt"
            elif bookfiles.looks_like_epub(payload, filename):
                chapters = bookfiles.epub_chapters(payload)
                if chapters is None:
                    return fail("FILE_TYPE")
                book_format = "epub"
            else:
                return fail("FILE_TYPE")
        except bookfiles.BookTooLarge:
            return fail("FILE_TOO_LARGE", message="EPUB 解压后超过上限")
        if not chapters:
            return fail("VALIDATION", message="没有可用正文")
        if len(chapters) > bookfiles.MAX_CHAPTERS:
            return fail("VALIDATION", message="章节数超过上限")
        title = request.form.get("title")
        if title is None or not str(title).strip():
            title = Path(filename).stem
        title = str(title).strip()[:80]
        if not title or any(unicodedata.category(ch).startswith("C") for ch in title):
            return fail("VALIDATION", message="书名格式不正确")
        author = request.form.get("author")
        if author is None or not str(author).strip():
            author = "佚名"
        else:
            author = str(author).strip()
            if code_len(author) < 1 or code_len(author) > 40 or any(unicodedata.category(ch).startswith("C") for ch in author):
                return fail("VALIDATION", message="作者格式不正确")
        raw_tags = request.form.get("tags") or ""
        pieces = [part.strip() for part in raw_tags.replace("，", ",").replace("\n", ",").split(",")]
        tags = [part for part in pieces if part]
        if len(tags) > 8 or any(code_len(tag) > 10 or has_control_or_space(tag) for tag in tags):
            return fail("VALIDATION", message="标签格式不正确")
        visibility = request.form.get("visibility") or "private"
        if visibility not in {"public", "private"}:
            return fail("VALIDATION", message="可见范围不正确")
        cover = request.files.get("cover")
        cover_path = None
        if cover and cover.filename:
            cover_bytes = cover.read()
            if len(cover_bytes) > bookfiles.MAX_COVER_BYTES:
                return fail("FILE_TOO_LARGE", message="封面超过2MB")
            if bookfiles.sniff_image(cover_bytes) is None:
                return fail("FILE_TYPE", message="封面仅支持 png、jpeg、webp")
            try:
                png = bookfiles.cover_png(cover_bytes)
            except Exception:
                return fail("FILE_TYPE", message="封面仅支持 png、jpeg、webp")
            cover_name = secrets.token_hex(16) + ".png"
            cover_path = data_dir() / "covers" / cover_name
            cover_path.write_bytes(png)
        stored = data_dir() / "files" / (secrets.token_hex(16) + suffix)
        stored.write_bytes(payload)
        now = iso(utcnow())
        audit("book.upload", f"{title} {len(payload)}B", g.user["id"])
        cursor = g.db.execute(
            """
            INSERT INTO books
              (owner_user_id, title, author, visibility, format, file_path, file_size, cover_path,
               tags_json, word_count, chapter_count, read_user_count, heat, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?)
            """,
            (
                g.user["id"],
                title,
                author,
                visibility,
                book_format,
                str(stored),
                len(payload),
                str(cover_path) if cover_path else None,
                json.dumps(tags, ensure_ascii=False),
                now,
            ),
        )
        book_id = g.db.last_id(cursor)
        total = 0
        chapter_rows = []
        for index, (chapter_title, content) in enumerate(chapters, start=1):
            words = code_len(content)
            total += words
            cursor = g.db.execute(
                """
                INSERT INTO chapters (book_id, chapter_index, title, content, word_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (book_id, index, chapter_title[:80], content, words),
            )
            chapter_rows.append(
                {"id": g.db.last_id(cursor), "index": index, "title": chapter_title[:80], "word_count": words}
            )
        g.db.execute(
            "UPDATE books SET word_count = ?, chapter_count = ? WHERE id = ?",
            (total, len(chapter_rows), book_id),
        )
        g.db.commit()
        book = load_book(book_id)
        return ok({"book": book_card(book, g.user["id"]), "chapters": chapter_rows}, 201)

    @app.get("/api/v1/books/<int:book_id>")
    def book_detail(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        card = book_card(book, g.user["id"])
        card.update(
            {
                "description": "",
                "heat": int(book["heat"]),
                "read_user_count": int(book["read_user_count"]),
                "owner_is_me": book["owner_user_id"] == g.user["id"],
            }
        )
        return ok(card)

    @app.delete("/api/v1/books/<int:book_id>")
    def delete_book(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        if book["owner_user_id"] != g.user["id"]:
            return fail("FORBIDDEN")
        for table in ("chapters", "shelf_items", "reading_progress", "bookmarks", "highlights", "tips"):
            g.db.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))
        g.db.execute("DELETE FROM books WHERE id = ?", (book_id,))
        audit("book.delete", f"{book['title']}", g.user["id"])
        g.db.commit()
        for key in ("file_path", "cover_path"):
            if book[key]:
                path = Path(book[key])
                if path.is_file():
                    path.unlink()
        return ok({"deleted": True})

    @app.get("/api/v1/books/<int:book_id>/chapters")
    def chapter_list(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        rows = many(
            g.db,
            "SELECT id, chapter_index, title, word_count FROM chapters WHERE book_id = ? ORDER BY chapter_index",
            (book_id,),
        )
        return ok(
            {
                "items": [
                    {"id": row["id"], "index": row["chapter_index"], "title": row["title"], "word_count": row["word_count"]}
                    for row in rows
                ]
            }
        )

    @app.get("/api/v1/books/<int:book_id>/chapters/<int:chapter_id>")
    def chapter_body(book_id: int, chapter_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        chapter = one(g.db, "SELECT * FROM chapters WHERE id = ? AND book_id = ?", (chapter_id, book_id))
        if not can_see(book, g.user["id"]) or chapter is None:
            return fail("NOT_FOUND")
        prev_row = one(
            g.db,
            "SELECT id FROM chapters WHERE book_id = ? AND chapter_index = ?",
            (book_id, chapter["chapter_index"] - 1),
        )
        next_row = one(
            g.db,
            "SELECT id FROM chapters WHERE book_id = ? AND chapter_index = ?",
            (book_id, chapter["chapter_index"] + 1),
        )
        return ok(
            {
                "id": chapter["id"],
                "book_id": book_id,
                "index": chapter["chapter_index"],
                "title": chapter["title"],
                "content": chapter["content"],
                "word_count": chapter["word_count"],
                "prev_chapter_id": prev_row["id"] if prev_row else None,
                "next_chapter_id": next_row["id"] if next_row else None,
            }
        )

    @app.get("/api/v1/books/<int:book_id>/cover")
    def cover(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        if book["cover_path"] and Path(book["cover_path"]).is_file():
            kind = bookfiles.sniff_image(Path(book["cover_path"]).read_bytes()) or "png"
            mime = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}[kind]
            return send_file(book["cover_path"], mimetype=mime)
        return send_file(
            __import__("io").BytesIO(bookfiles.gray_cover()),
            mimetype="image/png",
            max_age=0,
        )

    @app.get("/api/v1/books/<int:book_id>/download")
    def download(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]) or not Path(book["file_path"]).is_file():
            return fail("BOOK_NOT_FOUND")
        safe = "".join("_" if ch == '"' or ord(ch) < 32 else ch for ch in book["title"]) or "book"
        filename = f"{safe}.{book['format']}"
        return send_file(book["file_path"], as_attachment=True, download_name=filename)
