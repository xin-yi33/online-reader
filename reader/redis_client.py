"""可选的 Redis 集成。不配 READER_REDIS_URL 时一切回落 SQLite 路径，本地与测试不变。

- rate_hit / rate_count：Lua 定窗计数，替代 rate_events 表"先查再写"的竞态，
  且被限流的流量不再写数据库。
- hold_lock / release_locks：请求级互斥锁，把"查配额再写入"这类
  check-then-act 串行化；锁在请求 teardown 时统一释放（见 web.py）。
"""

from __future__ import annotations

import logging
import secrets

from flask import g

from . import config

log = logging.getLogger(__name__)

_MISSING = object()
_client = _MISSING

# 计数与释放都走 Lua：一次往返内原子完成，不残留无 TTL 的计数键、不误删别人的锁。
_RATE_LUA = """
local n = redis.call('incr', KEYS[1])
if n == 1 then redis.call('pexpire', KEYS[1], ARGV[1]) end
return n
"""

_RELEASE_LUA = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


def get_client():
    """READER_REDIS_URL 已配置且 redis 驱动可用时返回客户端，否则 None。"""
    global _client
    if _client is _MISSING:
        _client = None
        url = config.redis_url()
        if url:
            try:
                import redis
            except ImportError:
                log.warning("READER_REDIS_URL 已配置但未安装 redis 驱动，回落 SQLite 路径")
            else:
                _client = redis.Redis.from_url(
                    url,
                    decode_responses=True,
                    socket_timeout=2,
                    socket_connect_timeout=2,
                )
    return _client


def reset_client() -> None:
    """测试钩子：清掉缓存的客户端，下一次重新按环境变量连接。"""
    global _client
    _client = _MISSING


def rate_hit(client, bucket: str, seconds: int) -> int:
    """窗口内命中数（含本次）。窗口从第一次命中起算，与 SQLite 路径语义一致。"""
    return int(client.eval(_RATE_LUA, 1, f"rl:{bucket}", max(1, int(seconds * 1000))))


def rate_count(client, bucket: str) -> int:
    raw = client.get(f"rl:{bucket}")
    return int(raw) if raw else 0


def hold_lock(name: str, ttl_ms: int = 10_000) -> bool:
    """拿一把名字为 name 的互斥锁。拿到后挂到 g，由 teardown 统一释放。

    Redis 未配置或故障时返回 True——退化到无锁，等价于现有行为。
    返回 False 表示已有同名操作在进行中，调用方应直接拒绝本次请求。
    ttl_ms 是崩溃兜底：请求正常结束时锁随 teardown 提前释放。
    """
    client = get_client()
    if client is None:
        return True
    key = f"lock:{name}"
    token = secrets.token_hex(16)
    try:
        acquired = client.set(key, token, nx=True, px=max(1, int(ttl_ms)))
    except Exception:
        log.warning("redis lock acquire failed: %s", name, exc_info=True)
        return True
    if not acquired:
        return False
    locks = getattr(g, "_op_locks", None)
    if locks is None:
        locks = []
        g._op_locks = locks
    locks.append((key, token))
    return True


def release_locks() -> None:
    """释放本请求持有的全部锁。仅供 web.py 的 teardown 调用。"""
    locks = g.pop("_op_locks", [])
    if not locks:
        return
    client = get_client()
    if client is None:
        return
    for key, token in locks:
        try:
            client.eval(_RELEASE_LUA, 1, key, token)
        except Exception:
            log.warning("redis lock release failed: %s", key, exc_info=True)
