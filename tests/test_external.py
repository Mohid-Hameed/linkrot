import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from linkrot.external import MAX_REDIRECTS, check_url


class Handler(BaseHTTPRequestHandler):
    requests: list[tuple[str, str]] = []

    def _respond(self):
        type(self).requests.append((self.command, self.path))
        path = self.path
        if path == "/ok":
            self.send_response(200)
        elif path == "/gone":
            self.send_response(404)
        elif path == "/boom":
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
        elif path == "/slow":
            time.sleep(0.6)
            self.send_response(200)
        else:
            self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = do_GET = _respond

    def log_message(self, format, *args):
        pass


@pytest.fixture
def server():
    Handler.requests = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def test_ok_page_uses_head_only(server):
    result = check_url(f"{server}/ok")
    assert (result.status, result.error, result.ok) == (200, None, True)
    assert Handler.requests == [("HEAD", "/ok")]


def test_missing_page_reports_404(server):
    result = check_url(f"{server}/gone")
    assert (result.status, result.error, result.ok) == (404, None, False)


def test_server_error_status_is_reported(server):
    assert check_url(f"{server}/boom").status == 503


@pytest.mark.parametrize("path", ["/head-not-allowed", "/head-not-implemented"])
def test_head_rejection_falls_back_to_get(server, path):
    result = check_url(f"{server}{path}")
    assert result.status == 200
    assert Handler.requests == [("HEAD", path), ("GET", path)]


def test_get_fallback_status_is_final(server):
    assert check_url(f"{server}/get-also-405").status == 405
    assert [method for method, _ in Handler.requests] == ["HEAD", "GET"]


def test_redirects_up_to_the_limit_are_followed(server):
    result = check_url(f"{server}/hop/{MAX_REDIRECTS - 1}")
    assert (result.status, result.ok) == (200, True)


def test_too_many_redirects_is_an_error(server):
    result = check_url(f"{server}/hop/{MAX_REDIRECTS + 3}")
    assert not result.ok
    assert result.error == f"more than {MAX_REDIRECTS} redirects"


def test_timeout_is_reported_as_error(server):
    result = check_url(f"{server}/slow", timeout=0.1)
    assert (result.status, result.error, result.ok) == (None, "timed out", False)


def test_connection_refused_is_reported_as_error():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    result = check_url(f"http://127.0.0.1:{port}/", timeout=2)
    assert result.status is None
    assert result.error
    assert not result.ok
