"""Serve /ok and /gone on localhost, then run `linkrot check --external` on a page linking both."""

import tempfile
from pathlib import Path

from _demo_server import demo_server

from linkrot.cli import main


def run_demo() -> int:
    with demo_server(("/ok",)) as base, tempfile.TemporaryDirectory() as site:
        (Path(site) / "index.html").write_text(
            f'<a href="{base}/ok">fine</a>\n<a href="{base}/gone">missing</a>\n',
            encoding="utf-8",
        )
        return main(["check", site, "--external", "--exit-zero", "--no-cache"])


if __name__ == "__main__":
    raise SystemExit(run_demo())
