"""安全与资源上限。用临时数据库，不打印口令或验证码答案。"""

import io
import os
import tempfile
import unittest
import zipfile

ROOT = tempfile.mkdtemp(prefix="reader-sec-")
os.environ["READER_DATA_DIR"] = ROOT
os.environ["READER_SQLITE_PATH"] = os.path.join(ROOT, "reader.db")
os.environ["READER_SOURCE_ZIP"] = os.path.join(ROOT, "missing.zip")

from reader import books as bookfiles  # noqa: E402
from reader.db import connect, one  # noqa: E402
from reader.web import create_app  # noqa: E402


def epub_with_oversize_member() -> bytes:
    """声明大小超过成员上限的 EPUB（内容本身很小，靠 zip 声明大小触发）。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("META-INF/container.xml", """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>""")
        archive.writestr("content.opf", """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <manifest><item id="c1" href="c1.html" media-type="application/xhtml+xml"/></manifest>
  <spine><itemref idref="c1"/></spine>
</package>""")
        # 真写 >16MB 的重复内容：压缩后极小，解压声明大小超限，等价于炸弹样本。
        archive.writestr("c1.html", b"<p>" + b"0" * (bookfiles.MAX_EPUB_MEMBER_BYTES + 1) + b"</p>")
    return buffer.getvalue()


class SecurityTest(unittest.TestCase):
    def setUp(self):
        self.saved = dict(os.environ)
        self.app = create_app()
        self.client = self.app.test_client()
        conn = connect()
        try:
            for table in ("rate_events", "sessions", "captchas"):
                conn.execute(f"DELETE FROM {table}")
            conn.commit()
        finally:
            conn.close()
        self.client.get("/api/v1/captcha?purpose=login")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def csrf(self):
        cookie = self.client.get_cookie("read_csrf")
        return cookie.value

    def post(self, path, payload):
        return self.client.post(path, json=payload, headers={"X-CSRF-Token": self.csrf()})

    def register_and_login(self, email="sec@example.com"):
        created = self.post(
            "/api/v1/auth/register",
            {"username": "安", "email": email, "password": "Secu1234", "confirm_password": "Secu1234"},
        )
        self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
        cap = self.client.get("/api/v1/captcha?purpose=login").get_json()["data"]
        answer = str(eval(cap["question"].split("=")[0]))
        logged = self.post(
            "/api/v1/auth/login",
            {"email": email, "password": "Secu1234", "captcha_id": cap["captcha_id"], "captcha_answer": answer},
        )
        self.assertEqual(logged.status_code, 200, logged.get_data(as_text=True))

    def test_headers_and_no_store(self):
        response = self.client.get("/api/v1/captcha?purpose=login")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(response.headers.get("Referrer-Policy"), "same-origin")

    def test_reset_disabled_by_env(self):
        os.environ["READER_PASSWORD_RESET"] = "disabled"
        response = self.post(
            "/api/v1/auth/password/reset",
            {"email": "nobody@example.com", "captcha_id": "x", "captcha_answer": "1"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["code"], "RESET_DISABLED")

    def test_reset_disabled_in_production(self):
        os.environ["READER_ENV"] = "production"
        response = self.post(
            "/api/v1/auth/password/reset",
            {"email": "nobody@example.com", "captcha_id": "x", "captcha_answer": "1"},
        )
        self.assertEqual(response.get_json()["code"], "RESET_DISABLED")

    def test_epub_member_limit(self):
        payload = epub_with_oversize_member()
        self.assertTrue(bookfiles.looks_like_epub(payload, "bomb.epub"))
        with self.assertRaises(bookfiles.BookTooLarge):
            bookfiles.epub_chapters(payload)

    def test_epub_member_count_limit(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for index in range(bookfiles.MAX_EPUB_MEMBERS + 1):
                archive.writestr(f"f{index}.txt", "x")
        with self.assertRaises(bookfiles.BookTooLarge):
            bookfiles.epub_chapters(buffer.getvalue())

    def test_cover_reencode(self):
        from PIL import Image

        source = Image.new("RGB", (4000, 3000), "#336699")
        raw = io.BytesIO()
        source.save(raw, format="PNG")
        payload = raw.getvalue() + b"<script>alert(1)</script>"
        png = bookfiles.cover_png(payload)
        self.assertTrue(png.startswith(b"\x89PNG"))
        with Image.open(io.BytesIO(png)) as result:
            self.assertEqual(result.format, "PNG")
            self.assertLessEqual(max(result.size), 1200)

    def test_upload_defaults_private_and_quota(self):
        self.register_and_login()
        upload = self.client.post(
            "/api/v1/books",
            data={
                "file": (io.BytesIO("第一章 起\n正文".encode("utf-8")), "私有.txt"),
                "rights_confirmed": "true",
                "title": "私有",
            },
            headers={"X-CSRF-Token": self.csrf()},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 201, upload.get_data(as_text=True))
        self.assertEqual(upload.get_json()["data"]["book"]["visibility"], "private")

        os.environ["READER_QUOTA_BYTES"] = "1"
        denied = self.client.post(
            "/api/v1/books",
            data={
                "file": (io.BytesIO("正文".encode("utf-8")), "超额.txt"),
                "rights_confirmed": "true",
                "title": "超额",
            },
            headers={"X-CSRF-Token": self.csrf()},
            content_type="multipart/form-data",
        )
        self.assertEqual(denied.get_json()["code"], "QUOTA_EXCEEDED")

    def test_audit_and_health(self):
        self.register_and_login("audit@example.com")
        health = self.client.get("/api/v1/health")
        self.assertEqual(health.get_json()["data"]["status"], "up")
        conn = connect()
        try:
            row = one(conn, "SELECT action FROM audit_events WHERE action = 'auth.login' ORDER BY id DESC", ())
            self.assertIsNotNone(row)
            text = row["action"]
            self.assertNotIn("Secu1234", text)
        finally:
            conn.close()

    def test_wiki_cleanup_and_split(self):
        text = "卷前\n==卷一 开始==\n==12==\n甲{{% cite %}}乙[[条目|丙]]'''丁'''"
        chapters = bookfiles.split_txt(text)
        titles = [item[0] for item in chapters]
        self.assertIn("卷一 开始", titles)
        joined = "\n".join(content for _, content in chapters)
        self.assertNotIn("{{", joined)
        self.assertNotIn("[[", joined)
        self.assertNotIn("'''", joined)
        self.assertNotIn("==12==", joined)

        long_body = "段\n" + "字" * (bookfiles.MAX_CHAPTER_CHARS + 10)
        split = bookfiles.split_oversize([("长章", long_body)])
        self.assertGreater(len(split), 1)
        self.assertTrue(all(len(content) <= bookfiles.MAX_CHAPTER_CHARS for _, content in split))
        self.assertTrue(split[1][0].startswith("长章（"))


if __name__ == "__main__":
    unittest.main()
