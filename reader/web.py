"""HTTP 接口。装配层：中间件、启动建表、路由分发。答案、口令不进入响应和日志。"""

from __future__ import annotations

from flask import Flask, g, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from . import config, redis_client
from .db import connect, init_db
from .routes import register as register_routes
from .webkit import csrf_ok, fail, load_user

ALLOW_WHILE_MUST_CHANGE = {
    ("GET", "/api/v1/captcha"),
    ("GET", "/api/v1/auth/session"),
    ("GET", "/api/v1/me"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/password/change"),
}


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024
    app.config["JSON_AS_ASCII"] = False
    app.logger.setLevel("INFO")

    proxies = config.trusted_proxies()
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    conn = connect()
    try:
        init_db(conn)
    finally:
        conn.close()

    @app.before_request
    def open_db():
        if not request.path.startswith("/api/"):
            return None
        g.db = connect()
        g.user = load_user()
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not csrf_ok():
                return fail("CSRF_MISMATCH")
        if g.user and g.user["must_change_password"]:
            key = (request.method, request.path)
            if key not in ALLOW_WHILE_MUST_CHANGE:
                return fail("PASSWORD_CHANGE_REQUIRED")
        return None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        content_type = response.headers.get("Content-Type", "")
        if content_type.startswith("text/html"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; "
                "style-src 'self' 'unsafe-inline'; font-src 'self'; "
                "script-src 'self'; connect-src 'self'; "
                "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
            )
        return response

    @app.teardown_request
    def close_db(_exc):
        redis_client.release_locks()
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.errorhandler(RequestEntityTooLarge)
    def on_large(_exc):
        return fail("FILE_TOO_LARGE")

    @app.errorhandler(Exception)
    def on_error(exc):
        if isinstance(exc, HTTPException):
            return exc
        import traceback

        traceback.print_exc()
        return fail("INTERNAL")

    register_routes(app)
    return app
