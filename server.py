"""开发入口。生产请用 python -m reader.serve（Waitress），见 README.md。"""

from reader.web import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8765, debug=False)
