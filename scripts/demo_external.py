"""Serve /ok and /gone on localhost, then run `linkrot check --external` on a page linking both."""

import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from linkrot.cli import main


class DemoHandler(BaseHTTPRequestHandler):
    def respond(self):
        self.send_response(200 if self.path == "/ok" else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = do_GET = respond

    def log_message(self, message_format, *args):
        pass


def run_demo() -> int:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        with tempfile.TemporaryDirectory() as site:
            (Path(site) / "index.html").write_text(
                f'<a href="{base}/ok">fine</a>\n<a href="{base}/gone">missing</a>\n',
                encoding="utf-8",
            )
            return main(["check", site, "--external", "--exit-zero"])
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


if __name__ == "__main__":
    raise SystemExit(run_demo())
