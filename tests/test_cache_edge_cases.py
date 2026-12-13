import sqlite3

import pytest

from linkrot.cache import UrlCache
from linkrot.cli import main
from linkrot.external import UrlCheck
from tests.helpers import write_site
from tests.http_server import Handler

OK = UrlCheck(status=200)


class FixedClock:
    def __init__(self, now: float = 5_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def hits(path):
    return [seen for _, seen in Handler.requests if seen == path]


def cached_and_checked(err):
    summary = err.splitlines()[-1]
    return summary.split("(cached: ")[1].split(")")[0]


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://example.com/café/日本語", id="unicode"),
        pytest.param("https://example.com/a b/c%20d", id="space"),
        pytest.param("https://example.com/a\nb\tc", id="newline-and-tab"),
        pytest.param("https://example.com/'); DROP TABLE urls;--", id="sql-quotes"),
        pytest.param("https://example.com/" + "x" * 100_000, id="very-long"),
        pytest.param("", id="empty"),
    ],
)
def test_unusual_url_text_round_trips_exactly(tmp_path, url):
    clock = FixedClock()
    with UrlCache(tmp_path / "cache.sqlite", ttl_seconds=100, clock=clock) as cache:
        cache.put(url, OK)
        assert cache.get(url) == OK
        assert cache.get(url + "/") is None
    with sqlite3.connect(tmp_path / "cache.sqlite") as connection:
        assert connection.execute("SELECT url FROM urls").fetchall() == [(url,)]


@pytest.mark.parametrize("ttl", [0, 0.25])
def test_result_is_never_reused_at_or_after_a_tiny_ttl(tmp_path, ttl):
    clock = FixedClock()
    with UrlCache(tmp_path / "cache.sqlite", ttl_seconds=ttl, clock=clock) as cache:
        cache.put("https://example.com/", OK)
        assert (cache.get("https://example.com/") == OK) is (ttl > 0)
        clock.now += ttl
        assert cache.get("https://example.com/") is None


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
    assert cached_and_checked(capsys.readouterr().err) == "0, checked: 1"
    assert main(argv) == 0
    assert cached_and_checked(capsys.readouterr().err) == "1, checked: 0"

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
    assert cached_and_checked(capsys.readouterr().err) == f"0, checked: {count}"
    requests_after_first_run = len(Handler.requests)
    assert requests_after_first_run == count

    assert main(argv) == 0
    assert cached_and_checked(capsys.readouterr().err) == f"{count}, checked: 0"
    assert len(Handler.requests) == requests_after_first_run


def test_link_that_failed_once_is_rechecked_then_cached_after_it_recovers(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/flaky">x</a>\n'})
    argv = ["check", str(tmp_path), "--external", "--retries", "0"]
    argv += ["--cache", str(tmp_path / "c.sqlite")]

    assert main(argv) == 1
    assert "index.html:1  external 503" in capsys.readouterr().out
    assert main(argv) == 0
    assert cached_and_checked(capsys.readouterr().err) == "0, checked: 1"
    assert main(argv) == 0
    assert cached_and_checked(capsys.readouterr().err) == "1, checked: 0"
    assert len(hits("/flaky")) == 2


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
    assert cached_and_checked(captured.err) == "1, checked: 3"
    assert hits("/ok") == []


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


def test_cache_path_with_spaces_and_unicode_is_created_and_reused(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/ok">x</a>\n'})
    cache_file = tmp_path / "my cache" / "résultats 日本.sqlite"
    cache_file.parent.mkdir()
    argv = ["check", str(tmp_path), "--external", "--cache", str(cache_file)]

    assert main(argv) == 0
    assert main(argv) == 0
    assert cache_file.is_file()
    assert cached_and_checked(capsys.readouterr().err) == "1, checked: 0"
    assert len(hits("/ok")) == 1
