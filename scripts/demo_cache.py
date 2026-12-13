"""Run `linkrot check --external` twice against a localhost server with a temporary cache.

The first run requests every URL. The second run answers the two working URLs from the
cache and requests only the missing one again, because failures are never reused.
"""

import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from linkrot.cli import main

WORKING_PATHS = ("/ok", "/fine")


class DemoHandler(BaseHTTPRequestHandler):
    def respond(self):
        self.send_response(200 if self.path in WORKING_PATHS else 404)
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
        with tempfile.TemporaryDirectory() as workdir:
            site = Path(workdir) / "site"
            site.mkdir()
            (site / "index.html").write_text(
                f'<a href="{base}/ok">fine</a>\n'
                f'<a href="{base}/fine">also fine</a>\n'
                f'<a href="{base}/gone">missing</a>\n',
                encoding="utf-8",
            )
            cache_file = str(Path(workdir) / "cache.sqlite")
            for run in (1, 2):
                print(f"--- run {run} ---", flush=True)
                main(["check", str(site), "--external", "--exit-zero", "--cache", cache_file])
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_demo())
