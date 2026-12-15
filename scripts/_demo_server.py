"""Localhost server shared by the demo scripts."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class DemoHandler(BaseHTTPRequestHandler):
    def respond(self):
        working_paths = self.server.working_paths
        self.send_response(200 if self.path in working_paths else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = do_GET = respond

    def log_message(self, message_format, *args):
        pass


@contextmanager
def demo_server(working_paths: tuple[str, ...]) -> Iterator[str]:
    """Serve 200 for `working_paths` and 404 for everything else; yields the base URL."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
    httpd.working_paths = working_paths
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
