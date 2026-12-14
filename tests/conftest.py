import threading
from http.server import ThreadingHTTPServer

import pytest

from tests.http_server import Handler


@pytest.fixture(autouse=True)
def isolated_cwd(tmp_path_factory, monkeypatch):
    """Keep the default .linkrot-cache.sqlite out of the repo and out of other tests."""
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))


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
