"""Run the real program with a cache pre-filled the way an earlier run would leave it.

Nothing listens on the URLs used here, so a result can only come from the cache: a request
would turn into an "external" finding.
"""

import sqlite3
import subprocess
import sys
import time

import pytest

from linkrot.cache import UrlCache
from linkrot.external import UrlCheck
from tests.helpers import write_site

UNREACHABLE = "http://127.0.0.1:1"
HOUR = 3600
OK = UrlCheck(status=200, error=None)

SITE = {
    "index.html": (
        f'<a href="{UNREACHABLE}/alpha">a</a>\n'
        '<a href="missing.html">dead</a>\n'
        f'<a href="{UNREACHABLE}/beta">b</a>\n'
    ),
    "docs/guide.md": f"# Guide\n\n[a again]({UNREACHABLE}/alpha#intro)\n[bad](#nope)\n",
}


def run_linkrot(cwd, *args):
    # No retries: a refused connection would otherwise be retried with backoff.
    return subprocess.run(
        [sys.executable, "-m", "linkrot", *args, "--retries", "0"],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        timeout=60,
    )


def seed(cache_file, urls, *, age_seconds=60, check=OK):
    with UrlCache(cache_file, clock=lambda: time.time() - age_seconds) as cache:
        for url in urls:
            cache.put(url, check)


def stored_rows(cache_file):
    with sqlite3.connect(cache_file) as connection:
        return connection.execute(
            "SELECT url, status, error, checked_at FROM urls ORDER BY url"
        ).fetchall()


def test_fresh_cache_answers_every_url_and_the_report_is_exact(tmp_path):
    site = tmp_path / "site"
    write_site(site, SITE)
    seed(tmp_path / "cache.sqlite", [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"])

    completed = run_linkrot(
        tmp_path, "check", "site", "--external", "--cache", "cache.sqlite", "--timeout", "2"
    )

    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "docs/guide.md:4  missing heading  #nope",
        "index.html:2  broken link  missing.html",
        "2 problems (1 missing heading, 1 broken link)",
        "",
        "External",
        "no problems",
    ]
    assert completed.stderr.strip() == (
        "2 files scanned, 2 external URLs checked (cached: 2, checked: 0), 0 ignored"
    )


def test_default_cache_file_in_the_working_directory_is_used_without_the_flag(tmp_path):
    write_site(tmp_path / "site", SITE)
    seed(tmp_path / ".linkrot-cache.sqlite", [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"])

    completed = run_linkrot(tmp_path, "check", "site", "--external", "--timeout", "2")

    assert "(cached: 2, checked: 0)" in completed.stderr
    assert "external" not in completed.stdout.split("External", 1)[1]


def test_cache_file_inside_the_scanned_directory_is_not_scanned(tmp_path):
    write_site(tmp_path, SITE)
    seed(tmp_path / ".linkrot-cache.sqlite", [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"])

    completed = run_linkrot(tmp_path, "check", ".", "--external", "--timeout", "2")

    assert completed.stderr.startswith("2 files scanned, 2 external URLs checked (cached: 2")


def test_ttl_decides_whether_an_older_result_is_reused(tmp_path):
    write_site(tmp_path / "site", SITE)
    cache_file = tmp_path / "cache.sqlite"
    urls = [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"]
    seed(cache_file, urls, age_seconds=2 * HOUR)
    base = ["check", "site", "--external", "--cache", "cache.sqlite", "--timeout", "2"]

    long_ttl = run_linkrot(tmp_path, *base, "--cache-ttl", "3h")
    assert "(cached: 2, checked: 0)" in long_ttl.stderr

    short_ttl = run_linkrot(tmp_path, *base, "--cache-ttl", "1h")
    assert "(cached: 0, checked: 2)" in short_ttl.stderr
    assert short_ttl.stdout.count("  external ") == 3


def test_failed_check_is_stored_and_checked_again_on_the_next_run(tmp_path):
    write_site(tmp_path / "site", SITE)
    argv = ["check", "site", "--external", "--cache", "cache.sqlite", "--timeout", "2"]

    first = run_linkrot(tmp_path, *argv)
    second = run_linkrot(tmp_path, *argv)

    assert "(cached: 0, checked: 2)" in first.stderr
    assert "(cached: 0, checked: 2)" in second.stderr
    rows = stored_rows(tmp_path / "cache.sqlite")
    assert [row[0] for row in rows] == [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"]
    assert all(status is None and error for _, status, error, _ in rows)
    assert all(abs(time.time() - checked_at) < 120 for *_, checked_at in rows)


def test_stored_http_failure_is_not_reused_even_when_fresh(tmp_path):
    write_site(tmp_path / "site", SITE)
    seed(
        tmp_path / "cache.sqlite",
        [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"],
        check=UrlCheck(status=404, error=None),
    )

    completed = run_linkrot(
        tmp_path, "check", "site", "--external", "--cache", "cache.sqlite", "--timeout", "2"
    )

    assert "(cached: 0, checked: 2)" in completed.stderr
    assert "external 404" not in completed.stdout


def test_no_cache_ignores_a_fresh_cache_and_leaves_it_untouched(tmp_path):
    write_site(tmp_path / "site", SITE)
    cache_file = tmp_path / ".linkrot-cache.sqlite"
    seed(cache_file, [f"{UNREACHABLE}/alpha", f"{UNREACHABLE}/beta"])
    rows_before = stored_rows(cache_file)

    completed = run_linkrot(tmp_path, "check", "site", "--external", "--no-cache", "--timeout", "2")

    assert "(cached: 0, checked: 2)" in completed.stderr
    assert stored_rows(cache_file) == rows_before


@pytest.mark.parametrize("flags", [[], ["--exit-zero"]])
def test_run_without_external_ignores_the_cache_and_prints_no_counts(tmp_path, flags):
    write_site(tmp_path / "site", SITE)
    cache_file = tmp_path / ".linkrot-cache.sqlite"
    seed(cache_file, [f"{UNREACHABLE}/alpha"])
    rows_before = stored_rows(cache_file)

    completed = run_linkrot(tmp_path, "check", "site", *flags)

    assert completed.returncode == (0 if flags else 1)
    assert completed.stderr.strip() == ("2 files scanned, 3 external links not checked, 0 ignored")
    assert "External" not in completed.stdout
    assert stored_rows(cache_file) == rows_before
