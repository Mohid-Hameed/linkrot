import threading
import time
from http.server import BaseHTTPRequestHandler


class Handler(BaseHTTPRequestHandler):
    requests: list[tuple[str, str]] = []
    active = 0
    peak_active = 0
    lock = threading.Lock()
    # When set, /busy requests wait here so overlapping requests are forced, not timed.
    overlap: threading.Barrier | None = None

    def _respond(self):
        type(self).requests.append((self.command, self.path))
        path = self.path
        if path.startswith("/busy"):
            cls = type(self)
            with cls.lock:
                cls.active += 1
                cls.peak_active = max(cls.peak_active, cls.active)
            if cls.overlap is not None:
                try:
                    cls.overlap.wait(timeout=2)
                except threading.BrokenBarrierError:
                    pass
            with cls.lock:
                cls.active -= 1
            self.send_response(200)
        elif path == "/flaky":
            flaky_hits = sum(1 for _, seen in type(self).requests if seen == "/flaky")
            self.send_response(503 if flaky_hits == 1 else 200)
        elif path == "/ok":
            self.send_response(200)
        elif path == "/gone":
            self.send_response(404)
        elif path.split("?")[0] == "/boom":
            self.send_response(503)
        elif path == "/head-not-allowed":
            self.send_response(405 if self.command == "HEAD" else 200)
        elif path == "/head-not-implemented":
            self.send_response(501 if self.command == "HEAD" else 200)
        elif path == "/get-also-405":
            self.send_response(405)
        elif path.startswith("/hop/"):
            remaining = int(path.rsplit("/", 1)[1])
            self.send_response(302)
            self.send_header("Location", "/ok" if remaining == 0 else f"/hop/{remaining - 1}")
        elif path == "/no-location":
            self.send_response(302)
        elif path == "/slow":
            time.sleep(0.6)
            self.send_response(200)
        else:
            self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = do_GET = _respond

    def log_message(self, message_format, *args):
        pass
