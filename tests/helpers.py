import json
import os
import re
from pathlib import Path

import pytest

from linkrot.cli import main
from linkrot.resolver import Resolution, resolve_internal
from linkrot.scanner import scan_documents
from tests.http_server import Handler

needs_permissions = pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs permission enforcement"
)

_CACHE_COUNTS = re.compile(r"\(cached: (\d+), checked: (\d+)\)")


def write_site(root: Path, pages: dict[str, str]) -> None:
    for name, text in pages.items():
        page = root / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding="utf-8")


def check(root: Path) -> Resolution:
    return resolve_internal(root, scan_documents(root))


def hits(path: str) -> list[str]:
    """The requests the test server has received for `path`."""
    return [seen for _, seen in Handler.requests if seen == path]


def cache_counts(stderr: str) -> tuple[int, int]:
    """The (cached, checked) pair from the last run summary in `stderr`."""
    matches = _CACHE_COUNTS.findall(stderr)
    assert matches, f"no cache counts in: {stderr!r}"
    cached, checked = matches[-1]
    return int(cached), int(checked)


def run_json(capsys, *args):
    code = main(["check", *args, "--format", "json"])
    return code, json.loads(capsys.readouterr().out)


def run_html(tmp_path, capsys, *args):
    report = tmp_path / "report.html"
    code = main(["check", *args, "--html", str(report)])
    return code, capsys.readouterr(), report.read_text(encoding="utf-8")


def write_pyproject(directory: Path, body: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "pyproject.toml").write_text(body, encoding="utf-8")


def write_config(directory: Path, body: str) -> None:
    write_pyproject(directory, f"[tool.linkrot]\n{body}\n")
