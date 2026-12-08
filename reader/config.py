"""部署配置。全部走 READER_* 环境变量；默认值面向本机开发，不是公网。

- READER_ENV            development(默认) | production
- READER_BEHIND_PROXY   可信反代层数，>0 时启用 ProxyFix（默认 0）
- READER_SECURE_COOKIES 1/0；缺省时 production 视为 1，否则跟随请求 scheme
- READER_RATE_LIMIT     auto(默认：配了 READER_REDIS_URL 走 Redis，否则 SQLite) | db | off（交给网关做，见 README）
- READER_REDIS_URL      如 redis://127.0.0.1:6379/0；空=不启用 Redis
- READER_PASSWORD_RESET demo(响应回显临时密码) | disabled | auto(默认：dev→demo，prod→disabled)
- READER_RECHARGE      on(演示充值接口可用) | off | auto(默认：dev→on，prod→off)
- READER_QUOTA_BYTES    单用户书籍文件总字节数上限（默认 200MB）
- READER_QUOTA_BOOKS    单用户书籍数量上限（默认 100）
"""

from __future__ import annotations

import os

TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


def env() -> str:
    return os.environ.get("READER_ENV", "development").strip().lower() or "development"


def is_production() -> bool:
    return env() == "production"


def trusted_proxies() -> int:
    try:
        return max(0, int(os.environ.get("READER_BEHIND_PROXY", "0")))
    except ValueError:
        return 0


def secure_cookies() -> bool | None:
    """None = 自动：生产环境强制 True，其他环境跟随 request.is_secure。"""
    raw = os.environ.get("READER_SECURE_COOKIES", "").strip().lower()
    if raw in TRUE:
        return True
    if raw in FALSE:
        return False
    return True if is_production() else None


def redis_url() -> str | None:
    url = os.environ.get("READER_REDIS_URL", "").strip()
    return url or None


def rate_limit_mode() -> str:
    """auto=有 Redis 用 Redis、没有则 SQLite；db=强制 SQLite；off=限流交给网关。"""
    raw = os.environ.get("READER_RATE_LIMIT", "auto").strip().lower()
    return raw if raw in {"auto", "db", "off"} else "auto"


def password_reset_enabled() -> bool:
    """临时密码回显只允许在演示模式下存在。"""
    raw = os.environ.get("READER_PASSWORD_RESET", "auto").strip().lower()
    if raw == "demo":
        return True
    if raw == "disabled":
        return False
    return not is_production()


def demo_recharge_enabled() -> bool:
    """演示充值是无校验的送币口，生产默认关闭。"""
    raw = os.environ.get("READER_RECHARGE", "auto").strip().lower()
    if raw in TRUE:
        return True
    if raw in FALSE:
        return False
    return not is_production()


def upload_quota_bytes() -> int:
    try:
        return max(0, int(os.environ.get("READER_QUOTA_BYTES", str(200 * 1024 * 1024))))
    except ValueError:
        return 200 * 1024 * 1024


def upload_quota_books() -> int:
    try:
        return max(0, int(os.environ.get("READER_QUOTA_BOOKS", "100")))
    except ValueError:
        return 100
