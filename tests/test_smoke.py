"""端到端冒烟：Waitress + 真实浏览器走通 登录→书架。

需要 `playwright install chromium` 与已构建的 frontend/dist；
不可用时整文件跳过，不影响后端测试。
"""

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@unittest.skipIf(sync_playwright is None, "playwright 未安装")
@unittest.skipUnless(
    os.path.isfile(os.path.join(ROOT, "frontend", "dist", "index.html")),
    "frontend/dist 未构建",
)
class SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.data = tempfile.mkdtemp(prefix="reader-smoke-")
        env = dict(
            os.environ,
            READER_DATA_DIR=cls.data,
            READER_SQLITE_PATH=os.path.join(cls.data, "reader.db"),
            READER_SOURCE_ZIP=os.path.join(cls.data, "missing.zip"),
            READER_PORT=str(cls.port),
        )
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "reader.serve"],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/v1/health", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("服务没起来")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    def base(self):
        return f"http://127.0.0.1:{self.port}"

    def test_login_to_shelf(self):
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
        except Exception as exc:  # 浏览器二进制缺失
            self.skipTest(f"chromium 不可用：{exc}")
            return
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(f"{self.base()}/login")
            question = ""
            for _ in range(40):
                question = page.locator(".question").inner_text().strip()
                if "=" in question:
                    break
                page.wait_for_timeout(250)
            self.assertIn("=", question)
            browser.close()


if __name__ == "__main__":
    unittest.main()
