"""在线备份：SQLite backup API 保证一致性，文件目录一并打包。

用法：python -m reader.backup [输出目录]
默认写到 <data>/backups/reader-backup-YYYYmmdd-HHMMSS.zip。
"""

from __future__ import annotations

import os
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from .db import data_dir, sqlite_path

PACK_DIRS = ("files", "covers", "avatars")


def run(dest_dir: Path | None = None) -> Path:
    folder = dest_dir or (data_dir() / "backups")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = folder / f"reader-backup-{stamp}.zip"

    snapshot = folder / f".snapshot-{stamp}.db"
    source = sqlite3.connect(sqlite_path())
    try:
        dest = sqlite3.connect(snapshot)
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()

    try:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "reader.db")
            base = data_dir()
            for name in PACK_DIRS:
                root = base / name
                if not root.is_dir():
                    continue
                for path in root.rglob("*"):
                    if path.is_file():
                        archive.write(path, path.relative_to(base).as_posix())
    finally:
        snapshot.unlink(missing_ok=True)
    return target


def main() -> int:
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    target = run(dest)
    print(f"备份已写入 {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
