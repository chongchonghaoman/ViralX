"""Serve the static build with HTTP Range support for video seeking."""

from pathlib import Path

from flask import Flask

root = Path(__file__).resolve().parents[1] / "public"
app = Flask(__name__, static_folder=str(root), static_url_path="")


@app.get("/")
def index():
    return app.send_static_file("index.html")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=4173)
