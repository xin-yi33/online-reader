"""停止由启动器拉起的后台服务：先按 .run/reader.pid，再按端口兜底。"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_DIR = ROOT / ".run"
PID_FILE = RUN_DIR / "reader.pid"
PORT_FILE = RUN_DIR / "port.txt"

PORTS = [8765, *range(8766, 8806)]


def say(msg: str = "") -> None:
    print(msg, flush=True)


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def taskkill(pid: int) -> bool:
    proc = subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    say(f"  taskkill {pid} → exit {proc.returncode}")
    return proc.returncode == 0


def health_ok(port: int) -> bool:
    """确认端口上跑的是本项目，避免误杀别人的程序。"""
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1.5) as resp:
            return bool(json.loads(resp.read(4096).decode("utf-8", "replace")).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def listeners() -> dict[int, int]:
    """解析 netstat，拿到 LISTENING 状态的 端口 → PID。"""
    try:
        proc = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    table: dict[int, int] = {}
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        if parts[3].upper() != "LISTENING":
            continue
        local = parts[1].rsplit(":", 1)[-1]
        if not local.isdigit():
            continue
        port = int(local)
        if port in PORTS or port in (8765,):
            pid = parts[4]
            if pid.isdigit() and int(pid) > 0:
                table[port] = int(pid)
    return table


def main() -> int:
    setup_console()
    say("")
    say("  正在停止在线阅读系统…")
    stopped = False

    pid_text = ""
    if PID_FILE.is_file():
        pid_text = PID_FILE.read_text(encoding="utf-8").strip()
    if pid_text.isdigit():
        stopped = taskkill(int(pid_text)) or stopped

    port_text = ""
    if PORT_FILE.is_file():
        port_text = PORT_FILE.read_text(encoding="utf-8").strip()
    candidates = listeners()
    for port, pid in candidates.items():
        if port_text.isdigit() and int(port_text) == port:
            pass
        elif not health_ok(port):
            say(f"  端口 {port} 被 PID {pid} 占用，但不像本项目，跳过")
            continue
        say(f"  端口 {port} 被 PID {pid} 占用，结束它")
        stopped = taskkill(pid) or stopped

    time.sleep(0.8)
    for path in (PID_FILE, PORT_FILE):
        try:
            path.unlink()
        except OSError:
            pass

    if stopped or candidates or pid_text:
        say("  已停止。")
    else:
        say("  没发现正在运行的服务（可能已经停了）。")
    say("")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(1)
