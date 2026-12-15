"""Run `linkrot check --external` twice against a localhost server with a temporary cache.

The first run requests every URL. The second run answers the two working URLs from the
cache and requests only the missing one again, because failures are never reused.
"""

import tempfile
from pathlib import Path

from _demo_server import demo_server

from linkrot.cli import main

WORKING_PATHS = ("/ok", "/fine")


def run_demo() -> int:
    with demo_server(WORKING_PATHS) as base, tempfile.TemporaryDirectory() as workdir:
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
    return 0


if __name__ == "__main__":
    raise SystemExit(run_demo())
