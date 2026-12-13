import subprocess
import sys
from pathlib import Path

import pytest

from linkrot.cli import main
from tests.helpers import write_site
from tests.http_server import Handler

ROOT = Path(__file__).resolve().parent.parent


def write_page(root, server, *paths):
    write_site(root, {"index.html": "".join(f'<a href="{server}{path}">x</a>\n' for path in paths)})


def hits(path):
    return [seen for _, seen in Handler.requests if seen == path]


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
