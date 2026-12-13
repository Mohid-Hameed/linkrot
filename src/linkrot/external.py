import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import urlsplit

from linkrot.model import Document, Finding

MAX_REDIRECTS = 5
HEAD_UNSUPPORTED = frozenset({405, 501})
USER_AGENT = "linkrot"
RETRY_BACKOFF_SECONDS = 0.5


@dataclass(frozen=True)
class UrlCheck:
    """Outcome of one URL check: an HTTP status, or an error when no response arrived."""

    status: int | None = None
    error: str | None = None
    # True only for failures that may succeed on another attempt (timeouts, connection errors).
    transient: bool = False

    @property
    def ok(self) -> bool:
        # A 3xx that reaches the caller is a redirect urllib could not follow (no Location).
        return self.error is None and self.status is not None and self.status < 300


class _LimitedRedirects(urllib.request.HTTPRedirectHandler):
    # urllib's defaults (10 hops, 4 repeats) do not match the documented limit of 5.
    max_redirections = MAX_REDIRECTS
    max_repeats = MAX_REDIRECTS


class _RedirectLimitExceeded(Exception):
    pass


def _request_status(url: str, method: str, timeout: float) -> int:
    opener = urllib.request.build_opener(_LimitedRedirects)
    request = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as error:
        error.close()
        # urllib reports an exceeded hop limit as a 3xx HTTPError with this message;
        # other 3xx errors (missing Location, 300, 304) carry their own status.
        if 300 <= error.code < 400 and "infinite loop" in str(error.msg):
            raise _RedirectLimitExceeded from error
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
    return isinstance(error, OSError | HTTPException)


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
    workers: int = 8,
    budget: RetryBudget,
    backoff: float = RETRY_BACKOFF_SECONDS,
) -> dict[str, UrlCheck]:
    """Check each distinct URL, running at most `per_host` requests at once per host."""
    unique_urls = list(dict.fromkeys(urls))
    host_slots = {
        host: threading.Semaphore(max(per_host, 1))
        for host in {urlsplit(url).netloc.lower() for url in unique_urls}
    }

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

    with ThreadPoolExecutor(max_workers=max(workers, 1)) as pool:
        checks = list(pool.map(check_with_retries, unique_urls))
    return dict(zip(unique_urls, checks, strict=True))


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


def external_findings(
    documents: list[Document],
    *,
    timeout: float,
    per_host: int,
    workers: int,
    budget: RetryBudget,
) -> tuple[list[Finding], int]:
    """Check every http(s) link in `documents`; return the failures and the distinct URL count."""
    links = []
    urls = []
    malformed = []
    for document in documents:
        for link in document.links:
            try:
                url = _external_url(link.target)
            except ValueError as error:
                if link.target.lstrip().lower().startswith(("http:", "https:", "//")):
                    malformed.append(
                        Finding(document.path, link.line, f"external {error}", link.target)
                    )
                continue
            if url is not None:
                links.append((document, link))
                # Fragments are not sent to servers, so URLs differing only by fragment
                # are one request.
                urls.append(url)
    checks = check_urls(urls, timeout=timeout, per_host=per_host, workers=workers, budget=budget)
    findings = []
    for (document, link), url in zip(links, urls, strict=True):
        check = checks[url]
        if check.ok:
            continue
        reason = check.error if check.error is not None else check.status
        findings.append(Finding(document.path, link.line, f"external {reason}", link.target))
    findings.extend(malformed)
    findings.sort(key=lambda finding: (finding.path, finding.line))
    return findings, len(checks)
