import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from http.client import HTTPException, InvalidURL
from itertools import zip_longest
from urllib.parse import urlsplit

from linkrot.cache import UrlCache
from linkrot.model import EXTERNAL_KIND, Document, Finding, Link, UrlCheck
from linkrot.resolver import is_ignored

MAX_REDIRECTS = 5
HEAD_UNSUPPORTED = frozenset({405, 501})
DEFAULT_WORKERS = 8
USER_AGENT = "linkrot"
RETRY_BACKOFF_SECONDS = 0.5
# Results are saved in groups so a long run pays for few disk syncs but loses little on a crash.
CACHE_WRITE_BATCH = 50


class _RedirectLimitExceeded(Exception):
    pass


class _LimitedRedirects(urllib.request.HTTPRedirectHandler):
    # urllib's built-in limits (10 hops, 4 repeats, reported as a 3xx HTTPError) do not
    # match the documented limit of 5, so the hops are counted here instead.
    max_redirections = max_repeats = 2**31

    def http_error_302(self, req, fp, code, msg, headers):
        hops = sum(getattr(req, "redirect_dict", {}).values())
        if hops >= MAX_REDIRECTS:
            raise _RedirectLimitExceeded
        return super().http_error_302(req, fp, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _request_status(url: str, method: str, timeout: float) -> int:
    opener = urllib.request.build_opener(_LimitedRedirects)
    request = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as error:
        error.close()
        return error.code


def check_url(url: str, timeout: float = 10.0) -> UrlCheck:
    """Check one http(s) URL with HEAD, retrying with GET when the server rejects HEAD."""
    try:
        status = _request_status(url, "HEAD", timeout)
        if status in HEAD_UNSUPPORTED:
            status = _request_status(url, "GET", timeout)
    except _RedirectLimitExceeded:
        return UrlCheck(error=f"more than {MAX_REDIRECTS} redirects")
    except (OSError, HTTPException, ValueError) as error:
        return UrlCheck(error=_describe(error), transient=_is_transient(error))
    return UrlCheck(status=status)


def _is_transient(error: Exception) -> bool:
    if isinstance(error, urllib.error.URLError):
        # URLError("no host given") and similar carry a text reason and can never succeed.
        return isinstance(error.reason, OSError)
    return isinstance(error, OSError) or (
        isinstance(error, HTTPException) and not isinstance(error, InvalidURL)
    )


def _describe(error: Exception) -> str:
    if isinstance(error, urllib.error.URLError):
        reason = error.reason
        return "timed out" if isinstance(reason, TimeoutError) else str(reason)
    if isinstance(error, TimeoutError):
        return "timed out"
    return str(error) or type(error).__name__


class RetryBudget:
    """Retries left for a whole run, shared by every worker thread."""

    def __init__(self, total: int) -> None:
        self._remaining = max(total, 0)
        self._lock = threading.Lock()

    @property
    def remaining(self) -> int:
        with self._lock:
            return self._remaining

    def try_spend(self) -> bool:
        """Take one retry from the budget; False when none is left."""
        with self._lock:
            if self._remaining == 0:
                return False
            self._remaining -= 1
            return True


def _is_retryable(check: UrlCheck) -> bool:
    if check.status is None:
        return check.transient
    return check.status == 429 or check.status >= 500


def check_urls(
    urls: list[str],
    *,
    timeout: float = 10.0,
    per_host: int = 2,
    workers: int = DEFAULT_WORKERS,
    budget: RetryBudget,
    backoff: float = RETRY_BACKOFF_SECONDS,
    on_result: Callable[[str, UrlCheck], None] | None = None,
) -> dict[str, UrlCheck]:
    """Check each distinct URL, running at most `per_host` requests at once per host.

    `on_result` is called in the calling thread as each URL finishes, in completion order.
    """
    unique_urls = list(dict.fromkeys(urls))
    urls_by_host: dict[str, list[str]] = {}
    for url in unique_urls:
        urls_by_host.setdefault(urlsplit(url).netloc.lower(), []).append(url)
    host_slots = {host: threading.Semaphore(max(per_host, 1)) for host in urls_by_host}
    # Alternating hosts in the queue keeps workers from all blocking on one host's slots.
    submit_order = [
        url
        for round_urls in zip_longest(*urls_by_host.values())
        for url in round_urls
        if url is not None
    ]

    def check_with_retries(url: str) -> UrlCheck:
        slots = host_slots[urlsplit(url).netloc.lower()]
        attempt = 0
        while True:
            # The slot is released before backing off so a waiting retry does not
            # hold up other URLs on the same host.
            with slots:
                check = check_url(url, timeout)
            if check.ok or not _is_retryable(check) or not budget.try_spend():
                return check
            attempt += 1
            time.sleep(backoff * attempt)

    checks: dict[str, UrlCheck] = {}
    with ThreadPoolExecutor(max_workers=max(workers, 1)) as pool:
        futures = {pool.submit(check_with_retries, url): url for url in submit_order}
        try:
            for future in as_completed(futures):
                url = futures[future]
                checks[url] = future.result()
                if on_result is not None:
                    on_result(url, checks[url])
        except BaseException:
            # Leaving the pool otherwise waits for every queued URL, which stalls Ctrl-C.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return {url: checks[url] for url in unique_urls}


def _external_url(target: str) -> str | None:
    """The http(s) URL to request for `target`, or None when it is not an external link.

    Raises ValueError for a malformed external target.
    """
    parts = urlsplit(target)
    scheme = parts.scheme.lower()
    if scheme in ("http", "https"):
        return parts._replace(fragment="").geturl()
    if not scheme and target.lstrip().startswith("//"):
        # Protocol-relative links inherit the page's scheme; local files have none, so use https.
        return parts._replace(scheme="https", fragment="").geturl()
    return None


def _malformed_finding(document: Document, link: Link, error: ValueError) -> Finding | None:
    """A finding for an unparsable http(s) or protocol-relative link; None for other targets."""
    if link.target.lstrip().lower().startswith(("http:", "https:", "//")):
        return Finding(document.path, link.line, EXTERNAL_KIND, link.target, str(error))
    return None


@dataclass(frozen=True)
class ExternalReport:
    findings: list[Finding]
    # URLs requested over the network in this run.
    checked: int
    # URLs answered from the cache without a request.
    cached: int


def external_findings(
    documents: list[Document],
    *,
    timeout: float,
    per_host: int,
    workers: int,
    budget: RetryBudget,
    cache: UrlCache | None = None,
    ignore: tuple[re.Pattern[str], ...] = (),
) -> ExternalReport:
    """Check every http(s) link in `documents`.

    Results are written to `cache` while the run progresses, so an interrupted run
    keeps what it had finished.
    """
    # Fragments are not sent to servers, so URLs differing only by fragment are one request.
    to_check: list[tuple[Document, Link, str]] = []
    findings: list[Finding] = []
    for document in documents:
        for link in document.links:
            if is_ignored(link.target, ignore):
                continue
            try:
                url = _external_url(link.target)
            except ValueError as error:
                finding = _malformed_finding(document, link, error)
                if finding is not None:
                    findings.append(finding)
                continue
            if url is not None:
                to_check.append((document, link, url))
    unique_urls = list(dict.fromkeys(url for _, _, url in to_check))
    checks: dict[str, UrlCheck] = {}
    if cache is not None:
        for url in unique_urls:
            cached_check = cache.get(url)
            if cached_check is not None:
                checks[url] = cached_check
    cached_count = len(checks)
    unsaved: dict[str, UrlCheck] = {}

    def save_unsaved() -> None:
        if cache is not None and unsaved:
            cache.put_many(unsaved)
            unsaved.clear()

    def record(url: str, check: UrlCheck) -> None:
        unsaved[url] = check
        if len(unsaved) >= CACHE_WRITE_BATCH:
            save_unsaved()

    try:
        fresh_checks = check_urls(
            [url for url in unique_urls if url not in checks],
            timeout=timeout,
            per_host=per_host,
            workers=workers,
            budget=budget,
            on_result=record,
        )
    finally:
        save_unsaved()
    checks.update(fresh_checks)
    for document, link, url in to_check:
        check = checks[url]
        if not check.ok:
            reason = check.error if check.error is not None else check.status
            findings.append(
                Finding(document.path, link.line, EXTERNAL_KIND, link.target, str(reason))
            )
    findings.sort(key=lambda finding: (finding.path, finding.line))
    return ExternalReport(findings, checked=len(fresh_checks), cached=cached_count)
