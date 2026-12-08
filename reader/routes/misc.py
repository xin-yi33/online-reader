"""主题、钱包、打赏、元信息与静态页。"""

from __future__ import annotations

from ..webkit import *


def register(app: Flask) -> None:
    @app.get("/api/v1/themes")
    def themes():
        denied = require_user()
        if denied:
            return denied
        rows = many(
            g.db,
            """
            SELECT * FROM themes
            WHERE kind = 'preset' OR owner_user_id = ?
            ORDER BY CASE WHEN kind = 'preset' THEN 0 ELSE 1 END, id
            """,
            (g.user["id"],),
        )
        page = clamp_page(request.args.get("page"))
        items = [theme_payload(row, g.user) for row in slice_page(rows, page)]
        return ok({"items": items, "pagination": pagination(page, len(rows))})

    @app.post("/api/v1/themes")
    def create_theme():
        denied = require_user()
        if denied:
            return denied
        payload = request.get_json(silent=True) or {}
        name = payload.get("name")
        if not isinstance(name, str):
            return fail("VALIDATION", message="主题格式不正确")
        name = name.strip()
        if code_len(name) < 1 or code_len(name) > 10 or any(unicodedata.category(ch).startswith("C") for ch in name):
            return fail("VALIDATION", message="主题格式不正确")
        background = payload.get("background")
        text_color = payload.get("text_color")
        font = payload.get("font_family")
        from .core import COLOR_RE

        if not isinstance(background, str) or not COLOR_RE.match(background):
            return fail("VALIDATION", message="主题格式不正确")
        if not isinstance(text_color, str) or not COLOR_RE.match(text_color):
            return fail("VALIDATION", message="主题格式不正确")
        if font not in FONT_CODES:
            return fail("VALIDATION", message="主题格式不正确")
        count = one(
            g.db,
            "SELECT COUNT(*) AS n FROM themes WHERE kind = 'custom' AND owner_user_id = ?",
            (g.user["id"],),
        )
        if int(count["n"]) >= 5:
            return fail("VALIDATION", message="自定义主题最多5个")
        cursor = g.db.execute(
            """
            INSERT INTO themes
              (code, name, kind, owner_user_id, background, text_color, font_family, price_coins, preview_tone)
            VALUES (NULL, ?, 'custom', ?, ?, ?, ?, 0, ?)
            """,
            (name, g.user["id"], background, text_color, font, background),
        )
        g.db.commit()
        theme = theme_by_id(g.db.last_id(cursor))
        return ok(theme_payload(theme, fresh_user(g.user["id"])), 201)

    @app.post("/api/v1/themes/<int:theme_id>/apply")
    def apply_theme_route(theme_id: int):
        denied = require_user()
        if denied:
            return denied
        theme = theme_by_id(theme_id)
        if theme is None or (theme["kind"] == "custom" and theme["owner_user_id"] != g.user["id"]):
            return fail("NOT_FOUND")
        if not theme_unlocked(theme, g.user["id"]):
            return fail("THEME_LOCKED")
        apply_theme(g.user, theme)
        g.db.commit()
        return ok(theme_payload(theme, fresh_user(g.user["id"])))

    @app.post("/api/v1/themes/<int:theme_id>/unlock")
    def unlock_theme(theme_id: int):
        denied = require_user()
        if denied:
            return denied
        # 并发双击会重复扣款再撞 unlocks 主键；锁把第二次请求挡成可读错误
        if not hold_lock(f"theme:{g.user['id']}", ttl_ms=10_000):
            return fail("RATE_LIMITED", message="操作进行中，请稍后再试")
        theme = theme_by_id(theme_id)
        if theme is None or (theme["kind"] == "custom" and theme["owner_user_id"] != g.user["id"]):
            return fail("NOT_FOUND")
        price = int(theme["price_coins"])
        already = theme_unlocked(theme, g.user["id"])
        if not already:
            balance = charge_coins(g.user["id"], price)
            if balance is None:
                return fail("COIN_INSUFFICIENT")
            g.db.execute(
                """
                INSERT INTO coin_ledger (user_id, delta, balance_after, reason, ref_id, created_at)
                VALUES (?, ?, ?, 'unlock', ?, ?)
                """,
                (g.user["id"], -price, balance, str(theme_id), iso(utcnow())),
            )
            g.db.execute(
                "INSERT INTO user_theme_unlocks (user_id, theme_id, created_at) VALUES (?, ?, ?)",
                (g.user["id"], theme_id, iso(utcnow())),
            )
        apply_theme(fresh_user(g.user["id"]) if already else g.user, theme)
        g.db.commit()
        user = fresh_user(g.user["id"])
        return ok({"theme_id": theme_id, "coin_balance": int(user["coin_balance"]), "applied": True})

    @app.delete("/api/v1/themes/<int:theme_id>")
    def delete_theme(theme_id: int):
        denied = require_user()
        if denied:
            return denied
        theme = theme_by_id(theme_id)
        if theme is None:
            return fail("NOT_FOUND")
        if theme["kind"] != "custom":
            return fail("FORBIDDEN")
        if theme["owner_user_id"] != g.user["id"]:
            return fail("NOT_FOUND")
        settings = settings_of(g.user["settings_json"])
        if settings["theme_id"] == theme_id:
            settings["theme_id"] = 1
            g.db.execute(
                "UPDATE users SET settings_json = ? WHERE id = ?",
                (json.dumps(settings, ensure_ascii=False), g.user["id"]),
            )
        g.db.execute("DELETE FROM themes WHERE id = ?", (theme_id,))
        g.db.commit()
        current = settings_of(fresh_user(g.user["id"])["settings_json"])["theme_id"]
        return ok({"deleted": True, "theme_id": current})

    @app.get("/api/v1/wallet")
    def wallet():
        denied = require_user()
        if denied:
            return denied
        return ok(
            {
                "coin_balance": int(g.user["coin_balance"]),
                "demo_notice": "演示充值，不会产生真实支付",
            }
        )

    @app.get("/api/v1/wallet/packages")
    def packages():
        denied = require_user()
        if denied:
            return denied
        return ok({"items": list(PACKAGES)})

    @app.post("/api/v1/wallet/recharge")
    def recharge():
        denied = require_user()
        if denied:
            return denied
        if not hold_lock(f"recharge:{g.user['id']}", ttl_ms=10_000):
            return fail("RATE_LIMITED", message="操作进行中，请稍后再试")
        if not config.demo_recharge_enabled():
            return fail("NOT_FOUND")
        payload = request.get_json(silent=True) or {}
        package = next((item for item in PACKAGES if item["code"] == payload.get("package_code")), None)
        if package is None:
            return fail("VALIDATION", message="没有这个演示套餐")
        now = iso(utcnow())
        cursor = g.db.execute(
            "INSERT INTO recharge_orders (user_id, package_code, coins, created_at) VALUES (?, ?, ?, ?)",
            (g.user["id"], package["code"], package["coins"], now),
        )
        order_id = g.db.last_id(cursor)
        balance = grant_coins(g.user["id"], package["coins"])
        audit("wallet.recharge", package["code"], g.user["id"])
        g.db.execute(
            """
            INSERT INTO coin_ledger (user_id, delta, balance_after, reason, ref_id, created_at)
            VALUES (?, ?, ?, 'recharge', ?, ?)
            """,
            (g.user["id"], package["coins"], balance, str(order_id), now),
        )
        g.db.commit()
        return ok(
            {
                "package_code": package["code"],
                "credited_coins": package["coins"],
                "coin_balance": balance,
                "demo_notice": "演示充值，不会产生真实支付",
            }
        )

    @app.get("/api/v1/wallet/ledger")
    def ledger():
        denied = require_user()
        if denied:
            return denied
        page = clamp_page(request.args.get("page"))
        rows = many(
            g.db,
            """
            SELECT id, delta, balance_after, reason, ref_id, created_at
            FROM coin_ledger WHERE user_id = ? ORDER BY created_at DESC, id DESC
            """,
            (g.user["id"],),
        )
        return ok({"items": slice_page(rows, page), "pagination": pagination(page, len(rows))})

    @app.post("/api/v1/books/<int:book_id>/tip")
    def tip(book_id: int):
        denied = require_user()
        if denied:
            return denied
        book = load_book(book_id)
        if not can_see(book, g.user["id"]):
            return fail("BOOK_NOT_FOUND")
        # 双击/重连重试的并发打赏挡在锁外，避免误扣两次
        if not hold_lock(f"tip:{g.user['id']}", ttl_ms=10_000):
            return fail("RATE_LIMITED", message="操作进行中，请稍后再试")
        payload = request.get_json(silent=True) or {}
        try:
            coins = int(payload.get("coins"))
        except (TypeError, ValueError):
            return fail("VALIDATION", message="打赏数额不正确")
        if coins < 10 or coins > 1000 or coins % 10 != 0:
            return fail("VALIDATION", message="打赏数额不正确")
        balance = charge_coins(g.user["id"], coins)
        if balance is None:
            return fail("COIN_INSUFFICIENT")
        heat = int(book["heat"]) + coins
        now = iso(utcnow())
        cursor = g.db.execute(
            "INSERT INTO tips (user_id, book_id, coins, created_at) VALUES (?, ?, ?, ?)",
            (g.user["id"], book_id, coins, now),
        )
        g.db.execute("UPDATE books SET heat = heat + ? WHERE id = ?", (coins, book_id))
        g.db.execute(
            """
            INSERT INTO coin_ledger (user_id, delta, balance_after, reason, ref_id, created_at)
            VALUES (?, ?, ?, 'tip', ?, ?)
            """,
            (g.user["id"], -coins, balance, str(g.db.last_id(cursor)), now),
        )
        g.db.commit()
        new_heat = int(one(g.db, "SELECT heat AS h FROM books WHERE id = ?", (book_id,))["h"])
        return ok({"coin_balance": balance, "heat": new_heat})

    @app.get("/api/v1/meta/fonts")
    def fonts():
        denied = require_user()
        if denied:
            return denied
        return ok(
            {
                "items": [
                    {"code": code, "name": FONT_NAMES[code], "installed": font_installed(code)}
                    for code in FONT_CODES
                ]
            }
        )

    @app.get("/api/v1/meta/ranks")
    def ranks():
        denied = require_user()
        if denied:
            return denied
        return ok({"items": list(RANKS)})

    @app.get("/api/v1/system/source")
    def source():
        denied = require_user()
        if denied:
            return denied
        path = source_zip()
        if not path.is_file():
            return fail("SOURCE_MISSING")
        return send_file(path, mimetype="application/zip", as_attachment=True, download_name="online-reader-source.zip")

    @app.get("/api/v1/health")
    def health():
        one(g.db, "SELECT 1 AS n")
        return ok({"status": "up"})

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            return fail("NOT_FOUND")
        dist = ROOT / "frontend" / "dist"
        index = dist / "index.html"
        if not index.is_file():
            return (
                "前端还没有构建。在 frontend 目录执行 npm install 和 npm run build，然后重新启动。",
                503,
            )
        target = dist / path
        if path and target.is_file():
            # vite 产物带内容哈希，可长缓存；字体同理；index.html 不缓存
            if path.startswith("assets/"):
                response = send_from_directory(dist, path, max_age=31_536_000)
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                return response
            if path.startswith("fonts/"):
                return send_from_directory(dist, path, max_age=2_592_000)
            return send_from_directory(dist, path, max_age=3600)
        return send_from_directory(dist, "index.html", max_age=0)
