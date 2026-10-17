"""生产入口：Waitress WSGI 服务器。

  python -m reader.serve                 默认 127.0.0.1:8765
  READER_HOST=0.0.0.0 READER_PORT=8000 python -m reader.serve

公网部署应放在 Nginx 之后（TLS 终结 + 网关限流），并设：
  READER_ENV=production READER_BEHIND_PROXY=1
"""

from __future__ import annotations

import os

from waitress import serve

from .web import create_app


def main() -> None:
    host = os.environ.get("READER_HOST", "127.0.0.1")
    port = int(os.environ.get("READER_PORT", "8765"))
    threads = int(os.environ.get("READER_THREADS", "8"))
    app = create_app()
    serve(app, host=host, port=port, threads=threads)


if __name__ == "__main__":
    main()
