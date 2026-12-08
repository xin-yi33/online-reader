"""账号、验证码、会话、个人资料与阅读器设置。"""

from __future__ import annotations

import sqlite3

from ..webkit import *


def register(app: Flask) -> None:
    @app.get("/api/v1/captcha")
    def captcha():
        purpose = request.args.get("purpose")
        if purpose not in {"login", "reset"}:
            return fail("VALIDATION", message="验证码用途不正确")
        if too_many(f"captcha:{client_ip()}", 10, 60):
            g.db.commit()
            return fail("RATE_LIMITED")
        question, answer = captcha_question()
        captcha_id = secrets.token_hex(16)
        expires = iso(utcnow() + timedelta(seconds=120))
        g.db.execute(
            "INSERT INTO captchas (id, purpose, answer, expires_at, consumed_at) VALUES (?, ?, ?, ?, NULL)",
            (captcha_id, purpose, answer, expires),
        )
        g.db.commit()
        response = ok({"captcha_id": captcha_id, "question": question, "expires_in_seconds": 120})
        return set_csrf(response)

    @app.post("/api/v1/auth/register")
    def register():
        if too_many(f"register:{client_ip()}", 5, 3600):
            g.db.commit()
            return fail("RATE_LIMITED")
        payload = request.get_json(silent=True) or {}
        email = normalize_email(payload.get("email"))
        if email is None:
            g.db.commit()
            return fail("EMAIL_INVALID")
        if one(g.db, "SELECT id FROM users WHERE email = ?", (email,)):
            g.db.commit()
            return fail("EMAIL_EXISTS")
        username = valid_username(payload.get("username"))
        if username is None:
            g.db.commit()
            return fail("USERNAME_INVALID")
        if not password_ok(payload.get("password")):
            g.db.commit()
            return fail("PASSWORD_WEAK")
        if not password_ok(payload.get("confirm_password")):
            g.db.commit()
            return fail("PASSWORD_WEAK")
        if payload.get("password") != payload.get("confirm_password"):
            g.db.commit()
            return fail("PASSWORD_MISMATCH")
        now = iso(utcnow())
        try:
            g.db.execute(
                """
                INSERT INTO users
                  (email, username, password_hash, created_at, settings_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (email, username, hash_password(payload["password"]), now, json.dumps(DEFAULT_SETTINGS)),
            )
        except sqlite3.IntegrityError:
            # 并发双注册：先查再写挡不住，由 UNIQUE 兜底转成正常文案
            g.db.rollback()
            return fail("EMAIL_EXISTS")
        audit("auth.register", email)
        g.db.commit()
        return ok({"redirect": "/login"}, 201)

    @app.post("/api/v1/auth/login")
    def login():
        payload = request.get_json(silent=True) or {}
        captcha_error = consume_captcha("login", payload.get("captcha_id"), payload.get("captcha_answer"))
        if captcha_error:
            g.db.commit()
            return captcha_error
        email = normalize_email(payload.get("email"))
        password = payload.get("password") if isinstance(payload.get("password"), str) else ""
        user = one(g.db, "SELECT * FROM users WHERE email = ?", (email,)) if email else None
        if user is None:
            dummy_verify(password)
            g.db.commit()
            return fail("EMAIL_NOT_FOUND")
        locked = parse_iso(user["locked_until"])
        if locked and locked > utcnow():
            g.db.commit()
            return fail("ACCOUNT_LOCKED")
        matches = verify_password(user["password_hash"], password)
        if user["must_change_password"]:
            expires = parse_iso(user["temp_password_expires_at"])
            if expires is None or expires <= utcnow():
                matches = False
        if not matches:
            now = utcnow()
            window = parse_iso(user["login_fail_window_start"])
            count = int(user["login_fail_count"])
            if window is None or (now - window).total_seconds() > 15 * 60:
                count = 0
                window = now
            count += 1
            locked_until = iso(now + timedelta(minutes=15)) if count >= 5 else None
            g.db.execute(
                """
                UPDATE users
                SET login_fail_count = ?, login_fail_window_start = ?, locked_until = ?
                WHERE id = ?
                """,
                (count, iso(window), locked_until, user["id"]),
            )
            audit("auth.login_fail", email or "", user["id"])
            g.db.commit()
            return fail("ACCOUNT_LOCKED" if count >= 5 else "PASSWORD_WRONG")
        g.db.execute(
            """
            UPDATE users
            SET login_fail_count = 0, login_fail_window_start = NULL, locked_until = NULL
            WHERE id = ?
            """,
            (user["id"],),
        )
        token = issue_session(user["id"])
        audit("auth.login", "", user["id"])
        g.db.commit()
        response = ok({"user": public_user(user), "redirect": redirect_for(user)})
        return set_session_cookie(response, token)

    @app.get("/api/v1/auth/session")
    def session():
        if not g.user:
            return ok({"authenticated": False})
        return ok(
            {
                "authenticated": True,
                "user": public_user(g.user),
                "redirect": redirect_for(g.user),
            }
        )

    @app.post("/api/v1/auth/logout")
    def logout():
        denied = require_user()
        if denied:
            return denied
        token = request.cookies.get("read_session")
        if token:
            g.db.execute("DELETE FROM sessions WHERE token = ?", (session_key(token),))
        g.db.commit()
        return clear_session_cookie(ok({"redirect": "/login"}))

    @app.post("/api/v1/auth/password/reset")
    def reset_password():
        if not config.password_reset_enabled():
            return fail("RESET_DISABLED")
        payload = request.get_json(silent=True) or {}
        email = normalize_email(payload.get("email"))
        bucket = f"reset-ok:{email or '_'}"
        if email and count_bucket(bucket, 3600) >= 5:
            return fail("RATE_LIMITED")
        captcha_error = consume_captcha("reset", payload.get("captcha_id"), payload.get("captcha_answer"))
        if captcha_error:
            g.db.commit()
            return captcha_error
        user = one(g.db, "SELECT * FROM users WHERE email = ?", (email,)) if email else None
        if user is None:
            g.db.commit()
            return fail("EMAIL_NOT_FOUND")
        temporary = make_temp_password()
        expires = iso(utcnow() + timedelta(minutes=30))
        g.db.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = 1, temp_password_expires_at = ?
            WHERE id = ?
            """,
            (hash_password(temporary), expires, user["id"]),
        )
        g.db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        record_event(bucket, 3600)
        audit("password.reset", email or "")
        g.db.commit()
        return ok(
            {
                "temporary_password": temporary,
                "expires_in_seconds": 1800,
                "must_change_password": True,
                "notice": "这是一次性临时密码，不是原密码。关闭后不能再次查看。",
            }
        )

    @app.post("/api/v1/auth/password/change")
    def change_password():
        denied = require_user()
        if denied:
            return denied
        payload = request.get_json(silent=True) or {}
        current = payload.get("current_password") if isinstance(payload.get("current_password"), str) else ""
        matches = verify_password(g.user["password_hash"], current)
        if g.user["must_change_password"]:
            expires = parse_iso(g.user["temp_password_expires_at"])
            if expires is None or expires <= utcnow():
                matches = False
        if not matches:
            return fail("PASSWORD_WRONG")
        if not password_ok(payload.get("password")) or not password_ok(payload.get("confirm_password")):
            return fail("PASSWORD_WEAK")
        if payload.get("password") != payload.get("confirm_password"):
            return fail("PASSWORD_MISMATCH")
        g.db.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = 0, temp_password_expires_at = NULL
            WHERE id = ?
            """,
            (hash_password(payload["password"]), g.user["id"]),
        )
        token = request.cookies.get("read_session") or ""
        g.db.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token != ?",
            (g.user["id"], session_key(token)),
        )
        audit("auth.password_change", "", g.user["id"])
        g.db.commit()
        return ok({"redirect": "/console"})

    @app.get("/api/v1/me")
    def me():
        denied = require_user()
        if denied:
            return denied
        return ok(public_user(g.user))

    @app.patch("/api/v1/me")
    def patch_me():
        denied = require_user()
        if denied:
            return denied
        payload = request.get_json(silent=True) or {}
        username = valid_username(payload.get("username"))
        if username is None:
            return fail("USERNAME_INVALID")
        g.db.execute("UPDATE users SET username = ? WHERE id = ?", (username, g.user["id"]))
        g.db.commit()
        return ok(public_user(fresh_user(g.user["id"])))

    @app.post("/api/v1/me/avatar")
    def post_avatar():
        denied = require_user()
        if denied:
            return denied
        upload = request.files.get("file")
        if upload is None:
            return fail("FILE_TYPE", message="头像仅支持 png、jpeg、webp")
        payload = upload.read()
        if len(payload) > bookfiles.MAX_AVATAR_BYTES:
            return fail("FILE_TOO_LARGE", message="头像超过1MB")
        if bookfiles.sniff_image(payload) is None:
            return fail("FILE_TYPE", message="头像仅支持 png、jpeg、webp")
        try:
            png = bookfiles.square_png(payload, 256)
        except Exception:
            return fail("FILE_TYPE", message="头像仅支持 png、jpeg、webp")
        version = str(int(utcnow().timestamp()))
        path = data_dir() / "avatars" / f"{g.user['id']}.png"
        path.write_bytes(png)
        g.db.execute(
            "UPDATE users SET avatar_path = ?, avatar_version = ? WHERE id = ?",
            (str(path), version, g.user["id"]),
        )
        g.db.commit()
        return ok(public_user(fresh_user(g.user["id"])))

    @app.get("/api/v1/me/avatar")
    def get_avatar():
        denied = require_user()
        if denied:
            return denied
        path = g.user["avatar_path"]
        if path and Path(path).is_file():
            return send_file(path, mimetype="image/png")
        return send_file(
            __import__("io").BytesIO(bookfiles.default_avatar()),
            mimetype="image/png",
            max_age=0,
        )

    @app.get("/api/v1/me/settings")
    def get_settings():
        denied = require_user()
        if denied:
            return denied
        settings = settings_of(g.user["settings_json"])
        theme = theme_by_id(int(settings["theme_id"])) or theme_by_id(1)
        return ok(
            {
                **settings,
                "theme": {
                    "id": theme["id"],
                    "code": theme["code"],
                    "name": theme["name"],
                    "background": theme["background"],
                    "text_color": theme["text_color"],
                },
            }
        )

    @app.put("/api/v1/me/settings")
    def put_settings():
        denied = require_user()
        if denied:
            return denied
        payload = request.get_json(silent=True) or {}
        required = (
            "font_family",
            "font_size_px",
            "line_height",
            "brightness",
            "content_width_px",
            "page_mode",
            "theme_id",
        )
        if any(key not in payload for key in required):
            return fail("VALIDATION", message="设置值不正确")
        font = payload["font_family"]
        if font not in FONT_CODES or payload["font_size_px"] not in FONT_SIZES:
            return fail("VALIDATION", message="设置值不正确")
        try:
            height_value = float(payload["line_height"])
        except (TypeError, ValueError):
            return fail("VALIDATION", message="设置值不正确")
        matched_height = next((item for item in LINE_HEIGHTS if near(height_value, item)), None)
        if matched_height is None:
            return fail("VALIDATION", message="设置值不正确")
        try:
            brightness = int(payload["brightness"])
            width = int(payload["content_width_px"])
            theme_id = int(payload["theme_id"])
        except (TypeError, ValueError):
            return fail("VALIDATION", message="设置值不正确")
        if brightness < 20 or brightness > 100 or width not in CONTENT_WIDTHS:
            return fail("VALIDATION", message="设置值不正确")
        if payload["page_mode"] not in {"scroll", "chapter"}:
            return fail("VALIDATION", message="设置值不正确")
        theme = theme_by_id(theme_id)
        if theme is None or not theme_unlocked(theme, g.user["id"]):
            return fail("VALIDATION", message="设置值不正确")
        settings = {
            "font_family": font,
            "font_size_px": payload["font_size_px"],
            "line_height": matched_height,
            "brightness": brightness,
            "content_width_px": width,
            "page_mode": payload["page_mode"],
            "theme_id": theme_id,
        }
        g.db.execute(
            "UPDATE users SET settings_json = ? WHERE id = ?",
            (json.dumps(settings, ensure_ascii=False), g.user["id"]),
        )
        g.db.commit()
        g.user = fresh_user(g.user["id"])
        return get_settings()
