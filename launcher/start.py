"""一键启动器：依赖自检 → 前端构建（按需）→ 选端口 → 后台起 Waitress → 等健康检查 → 开浏览器。

设计目标：双击 `一键启动.bat` 之后什么都不用管；服务在后台跑，关掉这个黑窗口也不影响。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_DIR = ROOT / ".run"
LOG_DIR = ROOT / "logs"
PID_FILE = RUN_DIR / "reader.pid"
PORT_FILE = RUN_DIR / "port.txt"
URL_FILE = RUN_DIR / "url.txt"

FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
DIST_INDEX = DIST / "index.html"
SERVER_LOG = LOG_DIR / "server.log"

DEFAULT_PORT = 8765
PORT_SCAN = 40
FONTS_HINT = (
    "前端没构建过就要先构建；构建需要 Node.js（node + npm）。\n"
    "  装好 Node 后重开这个启动器，或者直接在本机跑一次：\n"
    "    cd frontend && npm ci && npm run build"
)
PYPI_MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"
REQUIRED_PACKAGES = (("flask", "flask"), ("waitress", "waitress"), ("PIL", "pillow"))


# ---------------------------------------------------------------- 控制台输出
def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def say(msg: str = "") -> None:
    print(msg, flush=True)


def step(msg: str) -> None:
    say(f"  · {msg}")


def banner(title: str) -> None:
    say("")
    say(f"─ {title} " + "─" * max(0, 46 - len(title) * 2))


def fail(msg: str, hint: str = "") -> int:
    say("")
    say(f"[失败] {msg}")
    if hint:
        for line in hint.splitlines():
            say(f"       {line}")
    say("")
    say("窗口会停在这里，方便看报错；按任意键退出。")
    return 1


# ---------------------------------------------------------------- 小工具
def have_module(module_name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def run(cmd: list[str], cwd: Path, label: str, timeout: int = 900) -> tuple[bool, str]:
    step(label)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )
    except FileNotFoundError:
        return False, f"找不到命令：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, f"{label} 超时（>{timeout}s）"
    output = proc.stdout or ""
    if proc.returncode != 0:
        tail = "\n".join(output.strip().splitlines()[-20:])
        return False, f"{label} 失败（exit {proc.returncode}）\n{tail}"
    return True, output


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def health_ok(port: int, timeout: float = 1.5) -> bool:
    url = f"http://127.0.0.1:{port}/api/v1/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", "replace")
        payload = json.loads(body)
        return bool(payload.get("ok"))
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
        return False


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    out = (proc.stdout or "").strip()
    return str(pid) in out


def running_instance() -> str | None:
    """返回已在运行的服务地址（如果启动器之前起过一个）。"""
    pid = read_text(PID_FILE)
    port = read_text(PORT_FILE)
    if pid.isdigit() and port.isdigit() and pid_alive(int(pid)) and health_ok(int(port)):
        return f"http://127.0.0.1:{port}/"
    return None


# ---------------------------------------------------------------- 各步骤
def ensure_dependencies() -> tuple[bool, str]:
    missing = [pip_name for module, pip_name in REQUIRED_PACKAGES if not have_module(module)]
    if not missing:
        step("Python 依赖齐全（flask / waitress / pillow）")
        return True, ""
    step(f"缺少依赖：{', '.join(missing)}，开始安装…")
    requirement = ROOT / "requirements.txt"
    base = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    if requirement.is_file():
        ok, detail = run(base + ["-r", str(requirement)], ROOT, "pip install -r requirements.txt")
        if ok:
            return True, ""
        ok, detail2 = run(base + ["-r", str(requirement), "-i", PYPI_MIRROR], ROOT, "换清华镜像重试")
        if ok:
            return True, ""
        return False, detail2 or detail
    ok, detail = run(base + list(missing), ROOT, "pip install")
    return (True, "") if ok else (False, detail)


def dist_is_stale() -> bool:
    if not DIST_INDEX.is_file():
        return True
    built_at = DIST_INDEX.stat().st_mtime
    watched: list[Path] = [FRONTEND / "index.html", FRONTEND / "vite.config.js", FRONTEND / "package.json"]
    for folder in ("src", "public"):
        base = FRONTEND / folder
        if base.is_dir():
            watched.extend(p for p in base.rglob("*") if p.is_file())
    return any(p.is_file() and p.stat().st_mtime > built_at for p in watched)


def ensure_frontend(force: bool = False) -> tuple[bool, str]:
    if not force and not dist_is_stale():
        step("前端已是最新构建，跳过构建")
        return True, ""
    step("前端需要构建（首次启动或源码有更新）")
    npm = None
    for name in ("npm.cmd", "npm.exe", "npm"):
        from shutil import which

        found = which(name)
        if found:
            npm = found
            break
    if not npm:
        return False, "本机找不到 npm（Node.js）。\n" + FONTS_HINT
    if not (FRONTEND / "node_modules").is_dir():
        ok, detail = run([npm, "ci"], FRONTEND, "npm ci（安装前端依赖）")
        if not ok:
            ok, detail = run([npm, "install"], FRONTEND, "npm ci 失败，改用 npm install")
            if not ok:
                return False, detail
    ok, detail = run([npm, "run", "build"], FRONTEND, "npm run build（打包前端）")
    if not ok:
        return False, detail
    if not DIST_INDEX.is_file():
        return False, "构建结束了但没找到 frontend/dist/index.html"
    return True, ""


def pick_port(preferred: int) -> int:
    if port_free(preferred):
        return preferred
    for port in range(preferred + 1, preferred + PORT_SCAN):
        if port_free(port):
            return port
    return 0


def start_server(port: int) -> tuple[int, str]:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "READER_HOST": "127.0.0.1",
            "READER_PORT": str(port),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
        }
    )
    flags = 0
    for name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW"):
        flags |= getattr(subprocess, name, 0)
    log = open(SERVER_LOG, "ab")
    log.write(f"\n\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} launcher start :{port} =====\n".encode("utf-8"))
    log.flush()
    proc = subprocess.Popen(
        [sys.executable, "-m", "reader.serve"],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
        close_fds=True,
    )
    return proc.pid, str(SERVER_LOG)


def wait_health(port: int, pid: int, seconds: int = 45) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if health_ok(port):
            return True
        if not pid_alive(pid):
            return False
        time.sleep(0.4)
    return False


def log_tail(lines: int = 25) -> str:
    if not SERVER_LOG.is_file():
        return "（没有日志文件）"
    try:
        text = SERVER_LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "（日志读不出来）"
    return "\n".join(text.strip().splitlines()[-lines:])


def kill_pid(pid: int) -> None:
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


# ---------------------------------------------------------------- 主流程
def main() -> int:
    parser = argparse.ArgumentParser(description="在线阅读系统 一键启动器")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="首选端口，默认 8765")
    parser.add_argument("--no-browser", action="store_true", help="只起服务，不自动开浏览器")
    parser.add_argument("--rebuild", action="store_true", help="强制重新构建前端")
    parser.add_argument("--restart", action="store_true", help="先停掉已在运行的实例再启动")
    args = parser.parse_args()

    setup_console()
    say("")
    say("  ┌────────────────────────────────────────────┐")
    say("  │        在线阅读系统 · 一键启动器           │")
    say("  └────────────────────────────────────────────┘")
    say(f"  项目目录：{ROOT}")

    if args.restart:
        existing_pid = read_text(PID_FILE)
        if existing_pid.isdigit():
            banner("停止旧实例")
            kill_pid(int(existing_pid))
            time.sleep(1)

    existing = running_instance()
    if not existing and not args.restart and health_ok(args.port):
        # pid 文件丢了，但首选端口上跑的就是本项目
        existing = f"http://127.0.0.1:{args.port}/"
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        PORT_FILE.write_text(str(args.port), encoding="utf-8")
        URL_FILE.write_text(existing, encoding="utf-8")
    if existing and not args.restart:
        banner("服务已经在跑")
        say(f"  地址：{existing}")
        if not args.no_browser:
            webbrowser.open(existing)
            say("  已为你打开浏览器。")
        say("")
        return 0

    banner("1/4 检查 Python 依赖")
    ok, detail = ensure_dependencies()
    if not ok:
        return fail("Python 依赖装不上", detail + "\n也可以手动执行：python -m pip install -r requirements.txt")

    banner("2/4 检查前端构建")
    ok, detail = ensure_frontend(force=args.rebuild)
    if not ok:
        return fail("前端构建没完成", detail)

    banner("3/4 启动后端服务")
    port = pick_port(args.port)
    if not port:
        return fail(f"{args.port}~{args.port + PORT_SCAN} 都被占用了", "先关掉占端口的程序，或用 --port 换一个端口")
    if port != args.port:
        step(f"{args.port} 被占用，改用 {port}")
    pid, log_path = start_server(port)
    step(f"进程 PID {pid}，日志 {log_path}")
    if not wait_health(port, pid):
        kill_pid(pid)
        return fail("服务起来了但健康检查没通过（/api/v1/health）", "最后几行日志：\n" + log_tail())

    url = f"http://127.0.0.1:{port}/"
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(pid), encoding="utf-8")
    PORT_FILE.write_text(str(port), encoding="utf-8")
    URL_FILE.write_text(url, encoding="utf-8")

    banner("4/4 打开浏览器")
    say(f"  地址：{url}")
    say("  停止：双击 停止服务.bat（或结束 PID " + str(pid) + "）")
    say(f"  日志：{log_path}")
    if args.no_browser:
        say("  （按 --no-browser 启动，没有自动开浏览器）")
    else:
        opened = webbrowser.open(url)
        say("  浏览器已打开" if opened else f"  浏览器没打开，手动访问上面地址就行")
    say("")
    say("  这个黑窗口可以关掉，服务在后台继续跑。")
    say("")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        say("\n已取消。")
        raise SystemExit(1)
