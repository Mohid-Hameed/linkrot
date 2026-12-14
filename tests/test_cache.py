import sqlite3

import pytest

from linkrot.cache import DEFAULT_TTL_SECONDS, UrlCache
from linkrot.external import UrlCheck

URL = "https://example.com/page"
OK = UrlCheck(status=200)


class FakeClock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def cache(tmp_path, clock):
    with UrlCache(tmp_path / "cache.sqlite", ttl_seconds=100, clock=clock) as opened:
        yield opened


def test_unknown_url_is_a_miss(cache):
    assert cache.get(URL) is None


def test_default_ttl_is_24_hours():
    assert DEFAULT_TTL_SECONDS == 86400


def test_fresh_ok_result_is_reused(cache, clock):
    cache.put(URL, OK)
    clock.now += 99
    assert cache.get(URL) == OK


def test_ok_result_expires_at_the_ttl(cache, clock):
    cache.put(URL, OK)
    clock.now += 100
    assert cache.get(URL) is None


def test_put_again_restarts_the_ttl(cache, clock):
    cache.put(URL, OK)
    clock.now += 90
    cache.put(URL, OK)
    clock.now += 90
    assert cache.get(URL) == OK


@pytest.mark.parametrize(
    "failure",
    [
        UrlCheck(status=404),
        UrlCheck(status=500),
        UrlCheck(status=302),
        UrlCheck(error="timed out", transient=True),
    ],
)
def test_failures_are_never_reused_even_when_fresh(cache, failure):
    cache.put(URL, failure)
    assert cache.get(URL) is None


def test_failure_is_stored_with_its_status_and_error(tmp_path, clock):
    path = tmp_path / "cache.sqlite"
    with UrlCache(path, clock=clock) as cache:
        cache.put(URL, UrlCheck(status=404))
        cache.put("https://example.com/down", UrlCheck(error="connection refused"))
    with sqlite3.connect(path) as connection:
        rows = connection.execute("SELECT url, status, error, checked_at FROM urls ORDER BY url")
        assert rows.fetchall() == [
            ("https://example.com/down", None, "connection refused", clock.now),
            (URL, 404, None, clock.now),
        ]


def test_fixed_link_replaces_its_failure_and_is_then_reused(cache):
    cache.put(URL, UrlCheck(status=404))
    assert cache.get(URL) is None
    cache.put(URL, OK)
    assert cache.get(URL) == OK


def test_results_persist_across_opens(tmp_path, clock):
    path = tmp_path / "cache.sqlite"
    with UrlCache(path, ttl_seconds=100, clock=clock) as first:
        first.put(URL, OK)
    with UrlCache(path, ttl_seconds=100, clock=clock) as second:
        assert second.get(URL) == OK


def test_clock_moving_backwards_makes_the_entry_a_miss(cache, clock):
    cache.put(URL, OK)
    clock.now -= 10
    assert cache.get(URL) is None


def test_urls_are_cached_independently(cache):
    cache.put(URL, OK)
    assert cache.get(URL + "?x=1") is None


def test_opening_an_existing_cache_keeps_its_rows(tmp_path, clock):
    path = tmp_path / "cache.sqlite"
    with UrlCache(path, clock=clock) as first:
        first.put(URL, OK)
    UrlCache(path, clock=clock).close()
    with UrlCache(path, clock=clock) as third:
        assert third.get(URL) == OK


def test_table_has_the_documented_columns(tmp_path):
    path = tmp_path / "cache.sqlite"
    UrlCache(path).close()
    with sqlite3.connect(path) as connection:
        columns = connection.execute("PRAGMA table_info(urls)").fetchall()
    assert [(column[1], column[5]) for column in columns] == [
        ("url", 1),
        ("status", 0),
        ("error", 0),
        ("checked_at", 0),
    ]


def test_missing_parent_directory_is_a_clear_error(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        UrlCache(tmp_path / "missing" / "cache.sqlite")


def test_put_many_stores_every_result(cache):
    cache.put_many({"https://a.example/": OK, "https://b.example/": OK})

    assert cache.get("https://a.example/") == OK
    assert cache.get("https://b.example/") == OK


def test_reopening_a_cache_that_holds_an_empty_url_row_works(tmp_path, clock):
    path = tmp_path / "cache.sqlite"
    with UrlCache(path, clock=clock) as first:
        first.put("", OK)

    with UrlCache(path, clock=clock) as second:
        assert second.get("") == OK
