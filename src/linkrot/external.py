import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException

MAX_REDIRECTS = 5
HEAD_UNSUPPORTED = frozenset({405, 501})
USER_AGENT = "linkrot"


@dataclass(frozen=True)
class UrlCheck:
    """Outcome of one URL check: an HTTP status, or an error when no response arrived."""

    status: int | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.status is not None and self.status < 400


class _LimitedRedirects(urllib.request.HTTPRedirectHandler):
    # urllib's defaults (10 hops, 4 repeats) do not match the documented limit of 5.
    max_redirections = MAX_REDIRECTS
    max_repeats = MAX_REDIRECTS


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
    except (OSError, HTTPException, ValueError) as error:
        return UrlCheck(error=_describe(error))
    if 300 <= status < 400:
        # urllib raises HTTPError with the redirect status once the hop limit is exceeded.
        return UrlCheck(status=status, error=f"more than {MAX_REDIRECTS} redirects")
    return UrlCheck(status=status)


def _describe(error: Exception) -> str:
    if isinstance(error, urllib.error.URLError):
        reason = error.reason
        return "timed out" if isinstance(reason, TimeoutError) else str(reason)
    if isinstance(error, TimeoutError):
        return "timed out"
    return str(error) or type(error).__name__
