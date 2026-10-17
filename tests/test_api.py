"""接口主路径。用临时数据库，不打印口令或验证码答案。"""

import io
import os
import tempfile
import unittest

ROOT = tempfile.mkdtemp(prefix="reader-test-")
os.environ["READER_DATA_DIR"] = ROOT
os.environ["READER_SQLITE_PATH"] = os.path.join(ROOT, "reader.db")
os.environ["READER_SOURCE_ZIP"] = os.path.join(ROOT, "missing.zip")

from reader.web import create_app  # noqa: E402


class ApiTest(unittest.TestCase):
    def setUp(self):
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

    def captcha(self, purpose="login"):
        response = self.client.get(f"/api/v1/captcha?purpose={purpose}")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertNotIn("answer", response.get_data(as_text=True))
        self.assertNotIn("answer", response.headers.get("Set-Cookie", ""))
        return body["data"]

    def csrf(self):
        cookie = self.client.get_cookie("read_csrf")
        return cookie.value

    def post(self, path, payload):
        return self.client.post(path, json=payload, headers={"X-CSRF-Token": self.csrf()})

    def test_register_login_reset_and_book(self):
        self.captcha()
        weak = self.post(
            "/api/v1/auth/register",
            {"username": "读者", "email": "Reader@Example.com", "password": "abcdefgh", "confirm_password": "abcdefgh"},
        )
        self.assertEqual(weak.get_json()["message"], "密码必须包含字母和数字，且不少于8位")
        mismatch = self.post(
            "/api/v1/auth/register",
            {"username": "读者", "email": "reader@example.com", "password": "Read1234", "confirm_password": "Read5678"},
        )
        self.assertEqual(mismatch.get_json()["message"], "两次密码不一致")
        created = self.post(
            "/api/v1/auth/register",
            {"username": "读者", "email": "Reader@Example.com", "password": "Read1234", "confirm_password": "Read1234"},
        )
        self.assertEqual(created.status_code, 201)
        self.assertIsNone(self.client.get_cookie("read_session"))
        exists = self.post(
            "/api/v1/auth/register",
            {"username": "另一人", "email": "reader@example.com", "password": "short", "confirm_password": "short"},
        )
        self.assertEqual(exists.get_json()["message"], "邮箱已存在")

        bad = self.captcha()
        wrong = self.post(
            "/api/v1/auth/login",
            {"email": "reader@example.com", "password": "Read1234", "captcha_id": bad["captcha_id"], "captcha_answer": "999"},
        )
        self.assertEqual(wrong.get_json()["message"], "验证码错误")
        reused = self.post(
            "/api/v1/auth/login",
            {"email": "reader@example.com", "password": "Read1234", "captcha_id": bad["captcha_id"], "captcha_answer": "999"},
        )
        self.assertEqual(reused.get_json()["code"], "CAPTCHA_WRONG")

        missing = self.captcha()
        missing_login = self.post(
            "/api/v1/auth/login",
            {
                "email": "nobody@example.com",
                "password": "Read1234",
                "captcha_id": missing["captcha_id"],
                "captcha_answer": str(eval(missing["question"].split("=")[0])),
            },
        )
        self.assertEqual(missing_login.get_json()["message"], "邮箱不存在")

        good = self.captcha()
        answer = str(eval(good["question"].split("=")[0]))
        logged = self.post(
            "/api/v1/auth/login",
            {"email": "reader@example.com", "password": "Read1234", "captcha_id": good["captcha_id"], "captcha_answer": answer},
        )
        self.assertEqual(logged.status_code, 200)
        self.assertEqual(logged.get_json()["data"]["redirect"], "/console")
        cookie = self.client.get_cookie("read_session")
        self.assertTrue(cookie.http_only)

        upload = self.client.post(
            "/api/v1/books",
            data={
                "file": (io.BytesIO("第一章 起\n甲\n第二章 承\n乙".encode("utf-8")), "山海.txt"),
                "rights_confirmed": "true",
                "title": "山海",
                "tags": "志怪",
            },
            headers={"X-CSRF-Token": self.csrf()},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 201, upload.get_data(as_text=True))
        chapters = upload.get_json()["data"]["chapters"]
        self.assertEqual([item["title"] for item in chapters], ["第一章 起", "第二章 承"])
        book_id = upload.get_json()["data"]["book"]["id"]
        chapter_id = chapters[1]["id"]
        saved = self.client.put(
            f"/api/v1/progress/{book_id}",
            json={"chapter_id": chapter_id, "offset": 0},
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertEqual(saved.status_code, 200)
        self.client.post(
            f"/api/v1/shelf/{book_id}",
            headers={"X-CSRF-Token": self.csrf()},
        )
        shelf = self.client.get("/api/v1/shelf").get_json()["data"]["items"]
        self.assertEqual(shelf[0]["title"], "山海")
        found = self.client.get("/api/v1/books/search?q=山海").get_json()["data"]
        self.assertEqual(found["items"][0]["id"], book_id)
        empty = self.client.get("/api/v1/books/search?q=没有这本书xyz").get_json()["data"]
        self.assertEqual(empty["message"], "查找不到")

        self.client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": self.csrf()})
        reset_cap = self.captcha("reset")
        reset_answer = str(eval(reset_cap["question"].split("=")[0]))
        reset = self.post(
            "/api/v1/auth/password/reset",
            {"email": "reader@example.com", "captcha_id": reset_cap["captcha_id"], "captcha_answer": reset_answer},
        )
        self.assertEqual(reset.status_code, 200)
        temporary = reset.get_json()["data"]["temporary_password"]
        self.assertEqual(len(temporary), 10)
        old = self.captcha()
        old_answer = str(eval(old["question"].split("=")[0]))
        old_login = self.post(
            "/api/v1/auth/login",
            {"email": "reader@example.com", "password": "Read1234", "captcha_id": old["captcha_id"], "captcha_answer": old_answer},
        )
        self.assertEqual(old_login.get_json()["message"], "密码错误")
        fresh = self.captcha()
        fresh_answer = str(eval(fresh["question"].split("=")[0]))
        temp_login = self.post(
            "/api/v1/auth/login",
            {
                "email": "reader@example.com",
                "password": temporary,
                "captcha_id": fresh["captcha_id"],
                "captcha_answer": fresh_answer,
            },
        )
        self.assertEqual(temp_login.get_json()["data"]["redirect"], "/account/password")
        blocked = self.client.get("/api/v1/shelf")
        self.assertEqual(blocked.get_json()["message"], "请先修改临时密码")
        changed = self.post(
            "/api/v1/auth/password/change",
            {"current_password": temporary, "password": "Read5678", "confirm_password": "Read5678"},
        )
        self.assertEqual(changed.get_json()["data"]["redirect"], "/console")

        poor = self.client.post(
            "/api/v1/themes/19/unlock",
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertEqual(poor.get_json()["message"], "书币不足")
        paid = self.post("/api/v1/wallet/recharge", {"package_code": "p30"})
        self.assertEqual(paid.get_json()["data"]["credited_coins"], 300)
        self.assertEqual(paid.get_json()["data"]["coin_balance"], 300)

    def answer_of(self, captcha):
        return str(eval(captcha["question"].split("=")[0]))

    def register_and_login(self, email, password="Read1234", username="读者"):
        if self.client.get_cookie("read_csrf") is None:
            self.captcha()
        created = self.post(
            "/api/v1/auth/register",
            {"username": username, "email": email, "password": password, "confirm_password": password},
        )
        self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
        cap = self.captcha()
        logged = self.post(
            "/api/v1/auth/login",
            {
                "email": email,
                "password": password,
                "captcha_id": cap["captcha_id"],
                "captcha_answer": self.answer_of(cap),
            },
        )
        self.assertEqual(logged.status_code, 200, logged.get_data(as_text=True))

    def test_acceptance_edges(self):
        from reader.core import captcha_question, rank_for, reading_label

        for _ in range(30):
            question, answer = captcha_question()
            self.assertRegex(question, r"^\d+ [+-] \d+ = \?$")
            self.assertEqual(eval(question.split("=")[0]), answer)
            self.assertGreaterEqual(answer, 0)
            self.assertLessEqual(answer, 100)
        self.assertEqual(rank_for(3599)["name"], "书童")
        self.assertEqual(rank_for(3600)["name"], "书生")
        self.assertEqual(reading_label(3600), "书生 · 已阅读 1 小时 0 分")

        odd = self.client.get("/api/v1/captcha?purpose=signup")
        self.assertEqual(odd.get_json()["message"], "验证码用途不正确")
        self.assertIn("charset=utf-8", odd.content_type)

        missing_api = self.client.get("/api/v1/no-such")
        self.assertEqual(missing_api.status_code, 404)
        self.assertIn("json", missing_api.content_type)
        self.assertEqual(missing_api.get_json()["code"], "NOT_FOUND")

        self.register_and_login("edge@example.com")
        blank = self.client.get("/api/v1/books/search?q=%20%20")
        self.assertEqual(blank.get_json()["message"], "请输入要查找的书名或作者")
        long = self.client.get("/api/v1/books/search?q=" + "书" * 51)
        self.assertEqual(long.get_json()["message"], "查找词过长")
        beyond = self.client.get("/api/v1/shelf?page=9").get_json()["data"]
        self.assertEqual(beyond["items"], [])
        self.assertEqual(beyond["pagination"]["total"], 0)
        self.assertEqual(self.client.get("/api/v1/shelf?page=0").get_json()["data"]["pagination"]["page"], 1)

        bad_settings = self.client.put(
            "/api/v1/me/settings",
            json={"font_family": "noto-serif-sc"},
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertEqual(bad_settings.get_json()["message"], "设置值不正确")
        preset = self.client.delete("/api/v1/themes/1", headers={"X-CSRF-Token": self.csrf()})
        self.assertEqual(preset.status_code, 403)
        unknown = self.post("/api/v1/wallet/recharge", {"package_code": "p1"})
        self.assertEqual(unknown.get_json()["message"], "没有这个演示套餐")
        source = self.client.get("/api/v1/system/source")
        self.assertEqual(source.get_json()["message"], "源码包尚未放置到服务器")

        upload = self.client.post(
            "/api/v1/books",
            data={
                "file": (io.BytesIO("秘密正文".encode("utf-8")), "私房.txt"),
                "rights_confirmed": "true",
                "title": "私房",
                "visibility": "private",
            },
            headers={"X-CSRF-Token": self.csrf()},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 201, upload.get_data(as_text=True))
        private_id = upload.get_json()["data"]["book"]["id"]
        chapter_id = upload.get_json()["data"]["chapters"][0]["id"]
        self.client.put(
            f"/api/v1/progress/{private_id}",
            json={"chapter_id": chapter_id, "offset": 0},
            headers={"X-CSRF-Token": self.csrf()},
        )
        quiet = self.client.post(
            "/api/v1/reading/heartbeat",
            json={
                "book_id": private_id,
                "visible": False,
                "focused": True,
                "active_within_60s": True,
                "client_delta_seconds": 30,
            },
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertEqual(quiet.get_json()["data"]["counted_seconds"], 0)
        counted = self.client.post(
            "/api/v1/reading/heartbeat",
            json={
                "book_id": private_id,
                "visible": True,
                "focused": True,
                "active_within_60s": True,
                "client_delta_seconds": 30,
            },
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertGreaterEqual(counted.get_json()["data"]["counted_seconds"], 1)
        self.assertLessEqual(counted.get_json()["data"]["counted_seconds"], 60)
        again = self.client.post(
            "/api/v1/reading/heartbeat",
            json={
                "book_id": private_id,
                "visible": True,
                "focused": True,
                "active_within_60s": True,
                "client_delta_seconds": 30,
            },
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertEqual(again.get_json()["data"]["counted_seconds"], 0)
        bad_tip = self.client.post(
            f"/api/v1/books/{private_id}/tip",
            json={"coins": 15},
            headers={"X-CSRF-Token": self.csrf()},
        )
        self.assertEqual(bad_tip.get_json()["message"], "打赏数额不正确")

        self.client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": self.csrf()})
        self.register_and_login("other@example.com", username="另一人")
        hidden = self.client.get(f"/api/v1/books/{private_id}")
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(hidden.get_json()["message"], "找不到这本书")
        cover = self.client.get(f"/api/v1/books/{private_id}/cover")
        self.assertEqual(cover.status_code, 404)
        self.assertIn("json", cover.content_type)
        removed = self.client.delete(f"/api/v1/books/{private_id}", headers={"X-CSRF-Token": self.csrf()})
        self.assertEqual(removed.status_code, 404)

        weak_confirm = self.post(
            "/api/v1/auth/password/change",
            {"current_password": "Read1234", "password": "Read9999", "confirm_password": "abcdefghi"},
        )
        self.assertEqual(weak_confirm.get_json()["message"], "密码必须包含字母和数字，且不少于8位")
        mismatch = self.post(
            "/api/v1/auth/password/change",
            {"current_password": "Read1234", "password": "Read9999", "confirm_password": "Read8888"},
        )
        self.assertEqual(mismatch.get_json()["message"], "两次密码不一致")


if __name__ == "__main__":
    unittest.main()
