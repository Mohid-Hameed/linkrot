import threading
from http.server import ThreadingHTTPServer

import pytest

from tests.http_server import Handler


@pytest.fixture
def server():
    Handler.requests = []
    Handler.active = Handler.peak_active = 0
    Handler.overlap = None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()
    thread.join()
