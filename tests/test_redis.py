"""Redis 路径：假客户端验证限流计数、互斥锁与故障回落。不连真 Redis。"""

import io
import os
import tempfile
import unittest

ROOT = tempfile.mkdtemp(prefix="reader-test-redis-")
os.environ["READER_DATA_DIR"] = ROOT
os.environ["READER_SQLITE_PATH"] = os.path.join(ROOT, "reader.db")
os.environ["READER_SOURCE_ZIP"] = os.path.join(ROOT, "missing.zip")

from reader import redis_client  # noqa: E402
from reader.web import create_app  # noqa: E402


class FakeRedis:
    """最小内存实现：set(nx/ex/px)、get、incr、eval（只认我们的两个脚本）。"""

    def __init__(self):
        self.store = {}

    def set(self, key, value, ex=None, px=None, nx=False):
        if nx and key in self.store:
            return None
        self.store[key] = str(value)
        return True

    def get(self, key):
        return self.store.get(key)

    def incr(self, key):
        self.store[key] = str(int(self.store.get(key, "0")) + 1)
        return int(self.store[key])

    def eval(self, script, numkeys, *args):
        key = args[0]
        if "incr" in script:
            return self.incr(key)
        if self.store.get(key) == args[1]:
            del self.store[key]
            return 1
        return 0


class BrokenRedis(FakeRedis):
    def eval(self, script, numkeys, *args):
        raise ConnectionError("redis down")


class RedisPathTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeRedis()
        os.environ["READER_REDIS_URL"] = "redis://127.0.0.1:6379/0"
        redis_client.reset_client()
        self._old_get = redis_client.get_client
        redis_client.get_client = lambda: self.fake
        self.app = create_app()
        self.client = self.app.test_client()
        from reader.db import connect, init_db

        conn = connect()
        try:
            init_db(conn)
            conn.execute("DELETE FROM rate_events")
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        redis_client.get_client = self._old_get
        redis_client.reset_client()
        os.environ.pop("READER_REDIS_URL", None)

    def test_rate_limit_counts_in_redis_not_db(self):
        for _ in range(10):
            response = self.client.get("/api/v1/captcha?purpose=login")
            self.assertEqual(response.status_code, 200)
        response = self.client.get("/api/v1/captcha?purpose=login")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.fake.get("rl:captcha:127.0.0.1"), "11")
        from reader.db import connect, one

        conn = connect()
        try:
            row = one(conn, "SELECT COUNT(*) AS n FROM rate_events")
        finally:
            conn.close()
        self.assertEqual(int(row["n"]), 0)

    def test_rate_limit_falls_back_to_db_when_redis_errors(self):
        redis_client.get_client = lambda: BrokenRedis()
        for _ in range(10):
            self.client.get("/api/v1/captcha?purpose=login")
        response = self.client.get("/api/v1/captcha?purpose=login")
        self.assertEqual(response.status_code, 429)
        from reader.db import connect, one

        conn = connect()
        try:
            row = one(conn, "SELECT COUNT(*) AS n FROM rate_events WHERE bucket LIKE 'captcha:%'")
        finally:
            conn.close()
        self.assertGreaterEqual(int(row["n"]), 10)

    def _register_and_login(self, email="a@b.com"):
        data = self.client.get("/api/v1/captcha?purpose=login").get_json()["data"]
        answer = str(eval(data["question"].split("=")[0]))
        self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "username": "alice",
                "password": "Passw0rd1",
                "confirm_password": "Passw0rd1",
            },
            headers={"X-CSRF-Token": self.client.get_cookie("read_csrf").value},
        )
        login = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": email,
                "password": "Passw0rd1",
                "captcha_id": data["captcha_id"],
                "captcha_answer": answer,
            },
            headers={"X-CSRF-Token": self.client.get_cookie("read_csrf").value},
        )
        self.assertEqual(login.status_code, 200, login.get_data(as_text=True))
        return login.get_json()["data"]["user"]["id"]

    def test_upload_lock_blocks_concurrent_and_releases(self):
        user_id = self._register_and_login()
        self.fake.set(f"lock:upload:{user_id}", "other-token", nx=True, px=60_000)
        csrf = self.client.get_cookie("read_csrf").value
        payload = {
            "rights_confirmed": "true",
            "file": (io.BytesIO("第一章 起\n甲\n第二章 承\n乙".encode("utf-8")), "a.txt"),
        }
        response = self.client.post(
            "/api/v1/books",
            data=payload,
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 429)

        self.fake.store.clear()
        payload["file"] = (io.BytesIO("第一章 起\n甲\n第二章 承\n乙".encode("utf-8")), "a.txt")
        response = self.client.post(
            "/api/v1/books",
            data=payload,
            content_type="multipart/form-data",
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertNotIn(f"lock:upload:{user_id}", self.fake.store)


if __name__ == "__main__":
    unittest.main()
