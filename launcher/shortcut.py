"""创建带图标的快捷方式：项目根目录一个「启动在线阅读系统」，桌面一个同名快捷方式。

用 PowerShell 的 WScript.Shell COM 建 .lnk；-EncodedCommand 传参，中文路径不会乱码。
"""

from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BAT = ROOT / "一键启动.bat"
ICON = ROOT / "assets" / "launcher.ico"

SHORTCUT_NAME = "启动在线阅读系统"


def say(msg: str = "") -> None:
    print(msg, flush=True)


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def ps_single(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def create_shortcut(target_dir_expr: str, out_dir: str) -> tuple[bool, str]:
    script = f"""
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Stop'
$desktop = {target_dir_expr}
if (-not (Test-Path -LiteralPath $desktop)) {{ throw "目标目录不存在: $desktop" }}
$shell = New-Object -ComObject WScript.Shell
$path = Join-Path $desktop {ps_single(SHORTCUT_NAME + '.lnk')}
$link = $shell.CreateShortcut($path)
$link.TargetPath = {ps_single(str(BAT))}
$link.WorkingDirectory = {ps_single(str(ROOT))}
$link.IconLocation = {ps_single(str(ICON))}
$link.Description = '一键启动在线阅读系统（本机服务 + 自动开浏览器）'
$link.WindowStyle = 7
$link.Save()
Write-Output $path
"""
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    output = (proc.stdout or "").strip()
    return proc.returncode == 0, output


def main() -> int:
    setup_console()
    say("")
    if not BAT.is_file():
        say(f"[失败] 找不到 {BAT}")
        return 1
    if not ICON.is_file():
        say("  图标不存在，先自动生成…")
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            import make_icon

            make_icon.main()
        except Exception as exc:  # noqa: BLE001
            say(f"  图标生成失败（不影响使用）：{exc}")

    say("  正在生成快捷方式…")
    ok_local, out_local = create_shortcut(ps_single(str(ROOT)), "root")
    say(f"  项目文件夹：{'OK  ' + out_local if ok_local else '失败 ' + out_local}")
    ok_desktop, out_desktop = create_shortcut("[Environment]::GetFolderPath('Desktop')", "desktop")
    say(f"  桌面：      {'OK  ' + out_desktop if ok_desktop else '失败 ' + out_desktop}")
    say("")
    if ok_local or ok_desktop:
        say("  以后双击「启动在线阅读系统」就能一键运行。")
        return 0
    say("  两个都没建成；可以直接双击 一键启动.bat 使用。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
