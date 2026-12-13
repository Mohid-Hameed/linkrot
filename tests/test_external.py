import socket
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from linkrot.external import MAX_REDIRECTS, RetryBudget, check_url, check_urls
from tests.http_server import Handler


def test_ok_page_uses_head_only(server):
    result = check_url(f"{server}/ok")
    assert (result.status, result.error, result.ok) == (200, None, True)
    assert Handler.requests == [("HEAD", "/ok")]


def test_missing_page_reports_404(server):
    result = check_url(f"{server}/gone")
    assert (result.status, result.error, result.ok) == (404, None, False)


def test_server_error_status_is_reported(server):
    assert check_url(f"{server}/boom").status == 503


@pytest.mark.parametrize("path", ["/head-not-allowed", "/head-not-implemented"])
def test_head_rejection_falls_back_to_get(server, path):
    result = check_url(f"{server}{path}")
    assert result.status == 200
    assert Handler.requests == [("HEAD", path), ("GET", path)]


def test_get_fallback_status_is_final(server):
    assert check_url(f"{server}/get-also-405").status == 405
    assert [method for method, _ in Handler.requests] == ["HEAD", "GET"]


def test_redirects_up_to_the_limit_are_followed(server):
    result = check_url(f"{server}/hop/{MAX_REDIRECTS - 1}")
    assert (result.status, result.ok) == (200, True)


def test_too_many_redirects_is_an_error(server):
    result = check_url(f"{server}/hop/{MAX_REDIRECTS + 3}")
    assert not result.ok
    assert result.error == f"more than {MAX_REDIRECTS} redirects"


def test_timeout_is_reported_as_error(server):
    result = check_url(f"{server}/slow", timeout=0.1)
    assert (result.status, result.error, result.ok) == (None, "timed out", False)


def test_connection_refused_is_reported_as_error():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    result = check_url(f"http://127.0.0.1:{port}/", timeout=2)
    assert result.status is None
    assert result.error
    assert not result.ok


def test_budget_spends_down_to_zero_and_stays_there():
    budget = RetryBudget(2)
    assert [budget.try_spend() for _ in range(3)] == [True, True, False]
    assert budget.remaining == 0


def test_negative_budget_is_treated_as_empty():
    assert RetryBudget(-1).try_spend() is False


def test_budget_is_exact_under_concurrent_spending():
    budget = RetryBudget(50)
    with ThreadPoolExecutor(max_workers=8) as pool:
        spent = list(pool.map(lambda _: budget.try_spend(), range(200)))
    assert sum(spent) == 50


@pytest.mark.parametrize("per_host", [1, 2, 3])
def test_per_host_cap_limits_concurrent_requests(server, per_host):
    urls = [f"{server}/busy{n}" for n in range(12)]
    Handler.overlap = threading.Barrier(per_host)
    checks = check_urls(urls, per_host=per_host, workers=12, budget=RetryBudget(0))
    assert all(check.ok for check in checks.values())
    assert Handler.peak_active == per_host


def test_each_host_gets_its_own_cap_so_two_hosts_run_two_requests_at_once(server):
    # 127.0.0.1 and localhost are different hosts, so each gets its own cap.
    Handler.overlap = threading.Barrier(2)
    port = server.rsplit(":", 1)[1]
    urls = [f"{server}/busy{n}" for n in range(4)] + [
        f"http://localhost:{port}/busy{n}" for n in range(4)
    ]
    check_urls(urls, per_host=1, workers=8, budget=RetryBudget(0))
    assert Handler.peak_active == 2


def test_duplicate_urls_are_requested_once(server):
    checks = check_urls([f"{server}/ok"] * 3, budget=RetryBudget(0))
    assert list(checks) == [f"{server}/ok"]
    assert Handler.requests == [("HEAD", "/ok")]


def test_retry_recovers_from_a_transient_server_error(server):
    budget = RetryBudget(3)
    checks = check_urls([f"{server}/flaky"], budget=budget, backoff=0)
    assert checks[f"{server}/flaky"].status == 200
    assert budget.remaining == 2


def test_retries_stop_once_the_budget_is_used_up(server):
    budget = RetryBudget(2)
    urls = [f"{server}/boom?{n}" for n in range(3)]
    checks = check_urls(urls, workers=1, budget=budget, backoff=0)
    assert {check.status for check in checks.values()} == {503}
    # 3 first attempts plus exactly the 2 retries the budget allowed.
    assert len(Handler.requests) == 5
    assert budget.remaining == 0


def test_client_errors_are_not_retried(server):
    budget = RetryBudget(5)
    check_urls([f"{server}/gone"], budget=budget, backoff=0)
    assert len(Handler.requests) == 1
    assert budget.remaining == 5


def test_connection_errors_are_retried_from_the_budget():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    budget = RetryBudget(2)
    url = f"http://127.0.0.1:{port}/"
    checks = check_urls([url], timeout=2, budget=budget, backoff=0)
    assert checks[url].error
    assert budget.remaining == 0


def test_redirect_without_location_reports_its_own_status(server):
    result = check_url(f"{server}/no-location")
    assert (result.status, result.error, result.ok) == (302, None, False)


def test_hostless_url_is_not_retried_and_spends_no_budget():
    budget = RetryBudget(3)
    checks = check_urls(["http:///nohost"], timeout=2, budget=budget, backoff=0)
    assert checks["http:///nohost"].error
    assert budget.remaining == 3
