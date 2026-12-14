import os
import sqlite3
import time

import pytest

from linkrot import external
from linkrot.cli import main
from tests.helpers import cache_counts, hits, write_site

# Port 9 (discard) is closed on test machines, so the check fails fast without a server.
UNREACHABLE_URL = "http://127.0.0.1:9/page"


def external_argv(root, *options):
    return ["check", str(root), "--external", "--retries", "0", *options]


def write_unreachable_link(root):
    write_site(root, {"index.html": f'<a href="{UNREACHABLE_URL}">x</a>\n'})


def make_cache_with_one_row(path, status, checked_at):
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE urls (url TEXT PRIMARY KEY, status, error, checked_at REAL NOT NULL)"
        )
        connection.execute(
            "INSERT INTO urls VALUES (?, ?, NULL, ?)", (UNREACHABLE_URL, status, checked_at)
        )
    connection.close()


def test_existing_urls_table_with_other_columns_exits_two_with_message(tmp_path, capsys):
    write_unreachable_link(tmp_path)
    cache_file = tmp_path / "old.sqlite"
    with sqlite3.connect(cache_file) as connection:
        connection.execute("CREATE TABLE urls (url TEXT, seen INTEGER)")
    connection.close()

    assert main(external_argv(tmp_path, "--cache", str(cache_file))) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("linkrot: ")
    assert "Traceback" not in captured.err


def test_cache_truncated_after_its_first_page_exits_with_a_message(tmp_path, capsys):
    write_unreachable_link(tmp_path)
    cache_file = tmp_path / "cut.sqlite"
    with sqlite3.connect(cache_file) as connection:
        connection.execute(
            "CREATE TABLE urls (url TEXT PRIMARY KEY, status, error, checked_at REAL NOT NULL)"
        )
        connection.executemany(
            "INSERT INTO urls VALUES (?, 200, NULL, ?)",
            [(f"http://127.0.0.1:9/{number}-{'x' * 200}", time.time()) for number in range(200)],
        )
    connection.close()
    with open(cache_file, "r+b") as handle:
        handle.truncate(4096)

    status = main(external_argv(tmp_path, "--cache", str(cache_file)))
    captured = capsys.readouterr()
    assert status == 2
    assert "linkrot: cannot open cache" in captured.err or "linkrot: cache error" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_read_only_cache_file_exits_two_with_message(tmp_path, capsys):
    write_unreachable_link(tmp_path)
    cache_file = tmp_path / "frozen.sqlite"
    assert main(external_argv(tmp_path, "--cache", str(cache_file))) == 1
    capsys.readouterr()
    write_site(tmp_path, {"other.html": '<a href="http://127.0.0.1:9/other">x</a>\n'})
    cache_file.chmod(0o444)

    status = main(external_argv(tmp_path, "--cache", str(cache_file)))
    captured = capsys.readouterr()
    assert status == 2
    assert "linkrot: cannot open cache" in captured.err


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_cache_in_a_read_only_directory_exits_two_with_message(tmp_path, capsys):
    write_unreachable_link(tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o555)
    try:
        status = main(external_argv(tmp_path, "--cache", str(locked / "c.sqlite")))
    finally:
        locked.chmod(0o755)
    captured = capsys.readouterr()
    assert status == 2
    assert "linkrot: cannot open cache" in captured.err
    assert captured.out == ""


@pytest.mark.parametrize("extra", [[], ["--exit-zero"]])
def test_empty_cache_path_is_refused_even_with_exit_zero(tmp_path, capsys, extra):
    write_unreachable_link(tmp_path)
    assert main(external_argv(tmp_path, "--cache", "", *extra)) == 2
    captured = capsys.readouterr()
    assert "linkrot: cannot open cache" in captured.err
    assert captured.out == ""


@pytest.mark.parametrize(
    ("status", "checked_at"),
    [(200, "yesterday"), ("fine", time.time())],
    ids=["text-timestamp", "text-status"],
)
def test_hand_edited_row_is_ignored_and_rechecked(tmp_path, capsys, status, checked_at):
    write_unreachable_link(tmp_path)
    cache_file = tmp_path / "edited.sqlite"
    make_cache_with_one_row(cache_file, status, checked_at)

    exit_status = main(external_argv(tmp_path, "--cache", str(cache_file)))
    captured = capsys.readouterr()
    assert exit_status == 1
    assert "cached: 0, checked: 1" in captured.err


@pytest.mark.parametrize("options", [[], ["--no-cache"]], ids=["internal-only", "no-cache"])
def test_garbage_default_cache_file_is_ignored_when_the_cache_is_not_used(
    tmp_path, capsys, monkeypatch, options
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".linkrot-cache.sqlite").write_bytes(b"not a database at all" * 100)
    write_unreachable_link(tmp_path)
    argv = ["check", ".", "--retries", "0"]
    if options:
        argv += ["--external", *options]

    status = main(argv)
    captured = capsys.readouterr()
    assert "cannot open cache" not in captured.err
    assert status == (1 if options else 0)
    assert (tmp_path / ".linkrot-cache.sqlite").read_bytes().startswith(b"not a database")


def test_write_lock_held_during_the_run_exits_two_with_cache_error(tmp_path, capsys, monkeypatch):
    write_unreachable_link(tmp_path)
    cache_file = tmp_path / "busy.sqlite"
    real_connect = sqlite3.connect
    monkeypatch.setattr(
        "linkrot.cache.sqlite3.connect", lambda path: real_connect(path, timeout=0.05)
    )
    holder = real_connect(cache_file, isolation_level=None)
    real_check_urls = external.check_urls

    def check_urls_while_locked(*args, **kwargs):
        holder.execute("BEGIN EXCLUSIVE")
        return real_check_urls(*args, **kwargs)

    monkeypatch.setattr(external, "check_urls", check_urls_while_locked)
    try:
        status = main(external_argv(tmp_path, "--cache", str(cache_file)))
    finally:
        holder.close()
    captured = capsys.readouterr()
    assert status == 2
    assert f"linkrot: cache error in {cache_file}: database is locked" in captured.err


def test_link_that_failed_once_is_rechecked_then_cached_after_it_recovers(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/flaky">x</a>\n'})
    argv = ["check", str(tmp_path), "--external", "--retries", "0"]
    argv += ["--cache", str(tmp_path / "c.sqlite")]

    assert main(argv) == 1
    assert "index.html:1  external 503" in capsys.readouterr().out
    assert main(argv) == 0
    assert cache_counts(capsys.readouterr().err) == (0, 1)
    assert main(argv) == 0
    assert cache_counts(capsys.readouterr().err) == (1, 0)
    assert len(hits("/flaky")) == 2


@pytest.mark.parametrize("kind", ["not-a-database", "directory"])
def test_unusable_cache_file_exits_two_with_message_before_any_output(tmp_path, capsys, kind):
    write_site(tmp_path, {"index.html": '<a href="http://127.0.0.1:9/ok">x</a>\n'})
    cache_path = tmp_path / "bad-cache"
    if kind == "directory":
        cache_path.mkdir()
    else:
        cache_path.write_bytes(b"this is plain text, definitely not a SQLite database" * 50)

    assert main(["check", str(tmp_path), "--external", "--cache", str(cache_path)]) == 2
    captured = capsys.readouterr()
    assert "linkrot: cannot open cache" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""
