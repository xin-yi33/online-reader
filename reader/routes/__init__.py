"""路由注册入口。"""

from __future__ import annotations

from flask import Flask

from . import auth, library, misc, reading


def register(app: Flask) -> None:
    for module in (auth, library, reading, misc):
        module.register(app)
