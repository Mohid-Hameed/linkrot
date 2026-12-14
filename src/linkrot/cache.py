import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from linkrot.external import UrlCheck

DEFAULT_TTL_SECONDS = 24 * 60 * 60

_SCHEMA = """
CREATE TABLE IF NOT EXISTS urls (
    url TEXT PRIMARY KEY,
    status INTEGER,
    error TEXT,
    checked_at REAL NOT NULL
)
"""


class UrlCache:
    """SQLite store of external check results, used from the thread that runs the check."""

    def __init__(
        self,
        path: Path | str,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._connection = sqlite3.connect(path)
        try:
            self._connection.execute(_SCHEMA)
            self._connection.commit()
            # Fail here, where the CLI reports it, rather than mid-run:
            # a foreign "urls" table or a read-only file only errors on first use otherwise.
            self._connection.execute("SELECT url, status, error, checked_at FROM urls LIMIT 0")
            # BEGIN IMMEDIATE alone succeeds on a read-only file, so attempt a real write.
            # OR REPLACE because the rollback restores a row that already has this key.
            self._connection.execute(
                "INSERT OR REPLACE INTO urls (url, status, error, checked_at) "
                "VALUES ('', NULL, NULL, 0)"
            )
            self._connection.rollback()
        except sqlite3.Error:
            self._connection.close()
            raise

    def get(self, url: str) -> UrlCheck | None:
        """Return a reusable result, or None when the URL must be checked again.

        Failures are stored but never returned, so a link that was fixed clears on the next run.
        """
        row = self._connection.execute(
            "SELECT status, error, checked_at FROM urls WHERE url = ?", (url,)
        ).fetchone()
        if row is None:
            return None
        status, error, checked_at = row
        # SQLite columns are loosely typed, so a hand-edited row can hold text here.
        if not isinstance(checked_at, int | float) or not (
            status is None or isinstance(status, int)
        ):
            return None
        check = UrlCheck(status=status, error=error)
        age = self._clock() - checked_at
        # A negative age means the clock moved backwards; such an entry cannot be trusted.
        if not check.ok or not 0 <= age < self._ttl_seconds:
            return None
        return check

    def put(self, url: str, check: UrlCheck) -> None:
        self.put_many({url: check})

    def put_many(self, checks: dict[str, UrlCheck]) -> None:
        """Store all results in one transaction, so a large run pays for one disk sync."""
        now = self._clock()
        with self._connection:
            self._connection.executemany(
                "INSERT OR REPLACE INTO urls (url, status, error, checked_at) VALUES (?, ?, ?, ?)",
                [(url, check.status, check.error, now) for url, check in checks.items()],
            )

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "UrlCache":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
