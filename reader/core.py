"""时间、口令、文案与字段校验。不记录口令或验证码答案。"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone

PBKDF2_ROUNDS = 200_000
DUMMY_SALT = b"reader-dummy-salt-v1"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
HEADING_RE = re.compile(
    r"^(?:第[0-9零一二三四五六七八九十百千万两〇]+[章回卷节部集].*|chapter\s+\d+.*)$",
    re.IGNORECASE,
)
TEMP_ALPHABET = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FONT_CODES = (
    "noto-serif-sc",
    "noto-sans-sc",
    "lxgw-wenkai",
    "lxgw-wenkai-screen",
    "zhuque-fangsong",
    "lxgw-neo-zhisong",
)
FONT_NAMES = {
    "noto-serif-sc": "思源宋体",
    "noto-sans-sc": "思源黑体",
    "lxgw-wenkai": "霞鹜文楷",
    "lxgw-wenkai-screen": "霞鹜文楷屏幕版",
    "zhuque-fangsong": "朱雀仿宋",
    "lxgw-neo-zhisong": "霞鹜新致宋",
}
FONT_SIZES = (14, 16, 18, 20, 22, 24, 28)
LINE_HEIGHTS = (1.5, 1.8, 2.0, 2.2)
CONTENT_WIDTHS = (640, 800, 960)
PACKAGES = (
    {"code": "p6", "name": "小小书库", "price_label": "6", "coins": 60, "bonus_label": "无加赠"},
    {"code": "p30", "name": "入门书库", "price_label": "30", "coins": 300, "bonus_label": "含加赠 30"},
    {"code": "p68", "name": "进阶书库", "price_label": "68", "coins": 680, "bonus_label": "含加赠 80"},
    {"code": "p128", "name": "私家书架", "price_label": "128", "coins": 1280, "bonus_label": "含加赠 180"},
    {"code": "p328", "name": "藏书楼", "price_label": "328", "coins": 3280, "bonus_label": "含加赠 480"},
    {"code": "p648", "name": "翰林院", "price_label": "648", "coins": 6480, "bonus_label": "含加赠 1000"},
)
RANKS = (
    {"code": "child", "name": "书童", "min_seconds": 0},
    {"code": "scholar", "name": "书生", "min_seconds": 3600},
    {"code": "xiucai", "name": "秀才", "min_seconds": 36000},
    {"code": "juren", "name": "举人", "min_seconds": 180000},
    {"code": "jinshi", "name": "进士", "min_seconds": 720000},
    {"code": "hanlin", "name": "翰林", "min_seconds": 1800000},
)
PRESET_THEMES = (
    (1, "light", "浅色", "#F7F3E8", "#2B2B2B", 0),
    (2, "dark", "深色", "#1C1C1C", "#E8E4DC", 0),
    (3, "wood", "木质黄", "#E7D3A1", "#3F2E16", 0),
    (4, "green", "护眼绿", "#D7E6D2", "#243126", 0),
    (5, "sepia", "暖褐", "#F3E6D4", "#4A3728", 0),
    (6, "night", "深夜蓝", "#172033", "#D7E2F2", 0),
    (7, "paper", "竹纸", "#F3F0E6", "#33302A", 0),
    (8, "ink", "松烟", "#111111", "#F2F2F2", 0),
    (9, "moss", "苔色", "#243028", "#E4EFE4", 20),
    (10, "lake", "湖青", "#D5E4E4", "#1D3333", 20),
    (11, "dusk", "暮色", "#3B2A3A", "#F3E4EE", 20),
    (12, "sand", "沙色", "#E9DCC6", "#3E3426", 30),
    (13, "plum", "梅子", "#F6E5EA", "#4C2A34", 30),
    (14, "tea", "茶汤", "#EFE2C9", "#3A2E1E", 30),
    (15, "slate", "石板", "#2E343B", "#E6E8EB", 40),
    (16, "dawn", "晨雾", "#E8EEF2", "#243039", 40),
    (17, "cinnabar", "朱砂", "#F8E8E2", "#4A241C", 60),
    (18, "pine", "松绿", "#1E2A24", "#E5F0E6", 60),
    (19, "goldleaf", "金箔", "#F4E7C5", "#3D3112", 80),
    (20, "abyss", "渊色", "#0E141C", "#D5DDEA", 100),
)
DEFAULT_SETTINGS = {
    "font_family": "noto-serif-sc",
    "font_size_px": 18,
    "line_height": 1.8,
    "brightness": 100,
    "content_width_px": 800,
    "page_mode": "scroll",
    "theme_id": 1,
}
MESSAGES = {
    "EMAIL_INVALID": (400, "邮箱格式不正确"),
    "EMAIL_NOT_FOUND": (400, "邮箱不存在"),
    "EMAIL_EXISTS": (400, "邮箱已存在"),
    "PASSWORD_WRONG": (400, "密码错误"),
    "PASSWORD_WEAK": (400, "密码必须包含字母和数字，且不少于8位"),
    "PASSWORD_MISMATCH": (400, "两次密码不一致"),
    "CAPTCHA_WRONG": (400, "验证码错误"),
    "CAPTCHA_EXPIRED": (400, "验证码已过期"),
    "USERNAME_INVALID": (400, "用户名需为1到10个字符"),
    "QUERY_REQUIRED": (400, "请输入要查找的书名或作者"),
    "FILE_TYPE": (400, "仅支持 txt 和 epub"),
    "ENCODING": (400, "无法识别文本编码，请使用 UTF-8 或 GBK"),
    "RIGHTS_REQUIRED": (400, "请确认拥有该文件的合法使用权"),
    "THEME_LOCKED": (400, "主题尚未解锁"),
    "COIN_INSUFFICIENT": (400, "书币不足"),
    "QUOTA_EXCEEDED": (400, "上传配额已用完，请删除旧书或联系管理员"),
    "RESET_DISABLED": (403, "当前部署未开放找回密码，请联系管理员重置"),
    "VALIDATION": (400, "请求不正确"),
    "UNAUTHORIZED": (401, "请先登录"),
    "CSRF_MISMATCH": (403, "页面已过期，请刷新后重试"),
    "FORBIDDEN": (403, "没有这笔操作的权限"),
    "PASSWORD_CHANGE_REQUIRED": (403, "请先修改临时密码"),
    "BOOK_NOT_FOUND": (404, "找不到这本书"),
    "NOT_FOUND": (404, "找不到对应内容"),
    "SOURCE_MISSING": (404, "源码包尚未放置到服务器"),
    "FILE_TOO_LARGE": (413, "文件超过20MB"),
    "ACCOUNT_LOCKED": (429, "尝试次数过多，请15分钟后再试"),
    "RATE_LIMITED": (429, "操作过于频繁，请稍后再试"),
    "INTERNAL": (500, "服务暂时不可用"),
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def code_len(text: str) -> int:
    return len(text)


def has_control_or_space(text: str) -> bool:
    for char in text:
        if char.isspace() or unicodedata.category(char).startswith("C"):
            return True
    return False


def normalize_email(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    # 这个站的管理员账号用字面邮箱「1」，浏览器和接口都要认。
    if email == "1":
        return email
    if not email or code_len(email) > 254 or not EMAIL_RE.match(email):
        return None
    return email


def valid_username(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    name = value.strip()
    if code_len(name) < 1 or code_len(name) > 10 or has_control_or_space(name):
        return None
    return name


def password_ok(value: object) -> bool:
    if not isinstance(value, str):
        return False
    if code_len(value) < 8 or code_len(value) > 64:
        return False
    has_letter = any(("A" <= ch <= "Z") or ("a" <= ch <= "z") for ch in value)
    has_digit = any("0" <= ch <= "9" for ch in value)
    return has_letter and has_digit


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(stored: str, password: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def dummy_verify(password: str) -> None:
    hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), DUMMY_SALT, PBKDF2_ROUNDS)


def make_temp_password() -> str:
    while True:
        chars = [secrets.choice(TEMP_ALPHABET) for _ in range(10)]
        text = "".join(chars)
        if password_ok(text):
            return text


def captcha_question() -> tuple[str, int]:
    operator = secrets.choice(["+", "-"])
    if operator == "+":
        left = secrets.randbelow(101)
        right = secrets.randbelow(101 - left)
        answer = left + right
    else:
        left = secrets.randbelow(101)
        right = secrets.randbelow(left + 1)
        answer = left - right
    return f"{left} {operator} {right} = ?", answer


def parse_captcha_answer(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not re.fullmatch(r"(0|[1-9][0-9]*)", text):
        return None
    return int(text)


def rank_for(seconds: int) -> dict:
    current = RANKS[0]
    for item in RANKS:
        if seconds >= item["min_seconds"]:
            current = item
    return {"code": current["code"], "name": current["name"]}


def reading_label(seconds: int) -> str:
    rank = rank_for(seconds)
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    return f"{rank['name']} · 已阅读 {hours} 小时 {minutes} 分"


def shanghai_text(value: str | None) -> str:
    moment = parse_iso(value)
    if moment is None:
        return ""
    local = moment.astimezone(timezone(timedelta(hours=8)))
    return local.strftime("%Y-%m-%d %H:%M")


def clamp_page(value: object) -> int:
    try:
        page = int(value)
    except (TypeError, ValueError):
        return 1
    return 1 if page < 1 else page


def pagination(page: int, total: int, page_size: int = 20) -> dict:
    page_count = (total + page_size - 1) // page_size if total else 0
    return {"page": page, "page_size": page_size, "total": total, "page_count": page_count}


def slice_page(items: list, page: int, page_size: int = 20) -> list:
    start = (page - 1) * page_size
    return items[start : start + page_size]


def is_subsequence(needle: str, haystack: str) -> bool:
    index = 0
    for char in needle:
        index = haystack.find(char, index)
        if index < 0:
            return False
        index += 1
    return True


def near(value: float, expected: float) -> bool:
    return abs(value - expected) < 0.001
