import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from linkrot.cache import DEFAULT_TTL_SECONDS, UrlCache
from linkrot.cli import build_parser, main
from linkrot.config import Settings
from linkrot.model import UrlCheck
from tests.helpers import cache_counts, hits, write_site
from tests.http_server import Handler

ROOT = Path(__file__).resolve().parent.parent
OK = UrlCheck(status=200)


def write_page(root, server, *paths):
    write_site(root, {"index.html": "".join(f'<a href="{server}{path}">x</a>\n' for path in paths)})


def test_second_run_makes_no_requests_for_fresh_ok_urls(tmp_path, capsys, server):
    write_page(tmp_path, server, "/ok", "/gone")
    cache = str(tmp_path / "cache.sqlite")
    argv = ["check", str(tmp_path), "--external", "--cache", cache]

    assert main(argv) == 1
    assert "cached: 0, checked: 2" in capsys.readouterr().err
    assert hits("/ok") == ["/ok"]

    assert main(argv) == 1
    captured = capsys.readouterr()
    assert "cached: 1, checked: 1" in captured.err
    assert "index.html:2  external 404" in captured.out
    assert hits("/ok") == ["/ok"]
    assert hits("/gone") == ["/gone", "/gone"]


def test_no_cache_requests_every_time_and_writes_no_file(tmp_path, capsys, server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_page(tmp_path, server, "/ok")
    for _ in range(2):
        assert main(["check", ".", "--external", "--no-cache"]) == 0
    assert "cached: 0, checked: 1" in capsys.readouterr().err
    assert len(hits("/ok")) == 2
    assert not (tmp_path / ".linkrot-cache.sqlite").exists()


def test_default_cache_file_is_created_in_the_current_directory(tmp_path, server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_page(tmp_path, server, "/ok")
    assert main(["check", ".", "--external"]) == 0
    assert (tmp_path / ".linkrot-cache.sqlite").is_file()


def test_cache_is_not_created_without_external(tmp_path, server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_page(tmp_path, server, "/ok")
    assert main(["check", "."]) == 0
    assert not (tmp_path / ".linkrot-cache.sqlite").exists()


def test_zero_ttl_rechecks_every_time(tmp_path, capsys, server):
    write_page(tmp_path, server, "/ok")
    argv = ["check", str(tmp_path), "--external", "--cache", str(tmp_path / "c.sqlite")]
    main([*argv, "--cache-ttl", "0"])
    main([*argv, "--cache-ttl", "0"])
    assert len(hits("/ok")) == 2
    assert "cached: 0, checked: 1" in capsys.readouterr().err


@pytest.mark.parametrize("ttl", ["90", "90s", "2m", "24h", "7d", "1.5h"])
def test_ttl_accepts_durations(tmp_path, server, ttl):
    write_page(tmp_path, server, "/ok")
    argv = ["check", str(tmp_path), "--external", "--cache", str(tmp_path / "c.sqlite")]
    assert main([*argv, "--cache-ttl", ttl]) == 0
    assert main([*argv, "--cache-ttl", ttl]) == 0
    assert len(hits("/ok")) == 1


@pytest.mark.parametrize("ttl", ["soon", "-5", "5w", "", "nan"])
def test_bad_ttl_exits_two(tmp_path, capsys, ttl):
    with pytest.raises(SystemExit) as exit_info:
        main(["check", str(tmp_path), "--cache-ttl", ttl])
    assert exit_info.value.code == 2
    assert "cache-ttl" in capsys.readouterr().err


def test_cache_and_no_cache_conflict(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        main(["check", str(tmp_path), "--cache", "c.sqlite", "--no-cache"])
    assert exit_info.value.code == 2


def test_unopenable_cache_exits_two_with_message(tmp_path, capsys, server):
    write_page(tmp_path, server, "/ok")
    missing_directory = tmp_path / "nope" / "c.sqlite"
    assert main(["check", str(tmp_path), "--external", "--cache", str(missing_directory)]) == 2
    captured = capsys.readouterr()
    assert "linkrot: cannot open cache" in captured.err
    assert captured.out == ""
    assert hits("/ok") == []


def test_demo_script_second_run_reports_cached_urls():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "demo_cache.py")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "cached: 0, checked: 3" in completed.stderr
    assert "cached: 2, checked: 1" in completed.stderr


def test_cache_ttl_defaults_to_24_hours():
    assert build_parser().parse_args(["check", "."]).cache_ttl is None
    assert Settings().cache_ttl == 24 * 60 * 60 == DEFAULT_TTL_SECONDS


def test_one_url_repeated_across_lines_files_and_fragments_is_one_cache_entry(
    tmp_path, capsys, server
):
    write_site(
        tmp_path,
        {
            "index.html": (
                f'<a href="{server}/ok">a</a>\n<a href="{server}/ok#top">b</a>\n'
                f'<a href="{server}/ok#bottom">c</a>\n'
            ),
            "other.html": f'<a href="{server}/ok">d</a>\n',
        },
    )
    cache_file = tmp_path / "cache.sqlite"
    argv = ["check", str(tmp_path), "--external", "--cache", str(cache_file)]

    assert main(argv) == 0
    assert cache_counts(capsys.readouterr().err) == (0, 1)
    assert main(argv) == 0
    assert cache_counts(capsys.readouterr().err) == (1, 0)

    assert len(hits("/ok")) == 1
    with sqlite3.connect(cache_file) as connection:
        assert connection.execute("SELECT url FROM urls").fetchall() == [(f"{server}/ok",)]


def test_many_distinct_urls_are_all_served_from_the_cache_on_the_second_run(
    tmp_path, capsys, server
):
    count = 150
    paths = [f"/busy/{number}" for number in range(count)]
    write_site(
        tmp_path,
        {"index.html": "".join(f'<a href="{server}{path}">x</a>\n' for path in paths)},
    )
    argv = ["check", str(tmp_path), "--external", "--cache", str(tmp_path / "c.sqlite")]

    assert main(argv) == 0
    assert cache_counts(capsys.readouterr().err) == (0, count)
    requests_after_first_run = len(Handler.requests)
    assert requests_after_first_run == count

    assert main(argv) == 0
    assert cache_counts(capsys.readouterr().err) == (count, 0)
    assert len(Handler.requests) == requests_after_first_run


def test_findings_keep_link_order_when_cached_and_fresh_urls_are_mixed(tmp_path, capsys, server):
    paths = ["/missing-a", "/ok", "/missing-b", "/ok", "/missing-c"]
    write_site(
        tmp_path,
        {"index.html": "".join(f'<a href="{server}{path}">x</a>\n' for path in paths)},
    )
    cache_file = tmp_path / "c.sqlite"
    with UrlCache(cache_file) as cache:
        cache.put(f"{server}/ok", OK)

    assert main(["check", str(tmp_path), "--external", "--cache", str(cache_file)]) == 1
    captured = capsys.readouterr()
    reported_lines = [
        int(line.split(":")[1].split()[0])
        for line in captured.out.splitlines()
        if line.startswith("index.html:")
    ]
    assert reported_lines == [1, 3, 5]
    assert cache_counts(captured.err) == (1, 3)
    assert hits("/ok") == []


def test_cache_path_with_spaces_and_unicode_is_created_and_reused(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/ok">x</a>\n'})
    cache_file = tmp_path / "my cache" / "résultats 日本.sqlite"
    cache_file.parent.mkdir()
    argv = ["check", str(tmp_path), "--external", "--cache", str(cache_file)]

    assert main(argv) == 0
    assert main(argv) == 0
    assert cache_file.is_file()
    assert cache_counts(capsys.readouterr().err) == (1, 0)
    assert len(hits("/ok")) == 1
