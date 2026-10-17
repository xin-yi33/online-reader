"""把当前源码打成 deploy/online-reader-source.zip。"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

from .db import ROOT, source_zip

SKIP_DIRS = {"data", "node_modules", "dist", "__pycache__", ".git"}
SKIP_FILES = {"公版小说.zip", "自定义模板.zip", "online-reader-source.zip"}


def allowed(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if any(part in SKIP_DIRS for part in relative.parts):
        return False
    if path.name in SKIP_FILES or path.suffix == ".pyc":
        return False
    return True


def main() -> int:
    target = source_zip()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".zip.partial")
    if temporary.exists():
        temporary.unlink()
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in ROOT.rglob("*"):
            if not path.is_file() or not allowed(path):
                continue
            if path.resolve() == target.resolve() or path.resolve() == temporary.resolve():
                continue
            archive.write(path, path.relative_to(ROOT).as_posix())
    temporary.replace(target)
    print(f"已写入 {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
