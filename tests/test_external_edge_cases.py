from pathlib import Path

import pytest

from linkrot.cli import main
from linkrot.external import RetryBudget, external_findings
from linkrot.model import Document, Link
from tests.helpers import write_site
from tests.http_server import Handler


def findings_for(targets, **options):
    document = Document(
        Path("page.html"), [Link(target, number) for number, target in enumerate(targets, 1)]
    )
    settings = {"timeout": 5.0, "per_host": 2, "workers": 4, "budget": RetryBudget(0)} | options
    report = external_findings([document], **settings)
    return report.findings, report.checked


def test_same_url_on_many_lines_is_requested_once_and_reported_per_line(server):
    findings, checked = findings_for([f"{server}/gone"] * 3)
    assert [finding.line for finding in findings] == [1, 2, 3]
    assert checked == 1
    assert len(Handler.requests) == 1


def test_urls_differing_only_by_fragment_share_one_request(server):
    findings, checked = findings_for([f"{server}/gone#a", f"{server}/gone#b", f"{server}/gone#"])
    assert [finding.target for finding in findings] == [
        f"{server}/gone#a",
        f"{server}/gone#b",
        f"{server}/gone#",
    ]
    assert checked == 1
    assert len(Handler.requests) == 1


def test_query_strings_make_urls_distinct(server):
    findings, checked = findings_for([f"{server}/boom?a=1", f"{server}/boom?a=2"])
    assert len(findings) == 2
    assert checked == 2
    assert len(Handler.requests) == 2


def test_many_urls_with_few_workers_all_report_in_link_order(server):
    targets = [f"{server}/missing-{number}" for number in range(60)]
    findings, checked = findings_for(targets, workers=3, per_host=1)
    assert [finding.target for finding in findings] == targets
    assert checked == 60


@pytest.mark.parametrize("option", ["per_host", "workers"])
@pytest.mark.parametrize("value", [0, -3])
def test_non_positive_pool_sizes_still_finish(server, option, value):
    findings, _ = findings_for([f"{server}/gone", f"{server}/ok"], **{option: value})
    assert [finding.label for finding in findings] == ["external 404"]


def test_uppercase_scheme_and_empty_path_are_checked(server):
    root = server.replace("http://", "HTTP://")
    findings, _ = findings_for([f"{root}/gone", root])
    assert [finding.label for finding in findings] == ["external 404", "external 404"]


@pytest.mark.parametrize("suffix", ["/has space", "/café", ":notaport/x", "/a\tb"])
def test_unusual_url_text_gives_a_finding_or_pass_not_a_crash(server, suffix):
    base = server if suffix.startswith("/") else "http://127.0.0.1"
    findings, checked = findings_for([base + suffix])
    assert checked == 1
    assert all(finding.label.startswith("external ") for finding in findings)


def test_external_flag_with_no_external_links_reports_zero_and_exits_zero(tmp_path, capsys):
    write_site(tmp_path, {"index.html": '<a href="#top">x</a><h1 id="top">t</h1>'})
    assert main(["check", str(tmp_path), "--external"]) == 0
    captured = capsys.readouterr()
    assert "0 external URLs" in captured.err
    assert "External" in captured.out


def test_protocol_relative_links_are_checked_over_https_and_counted(server):
    # The localhost test server speaks plain HTTP, so https fails to connect: the point is
    # that the link is requested and reported rather than dropped.
    host = server.removeprefix("http://")
    findings, checked = findings_for([f"//{host}/gone", "//[::1/x"])
    assert checked == 1
    assert [finding.line for finding in findings] == [1, 2]
    assert findings[0].kind == "external"
    assert findings[0].detail
    assert findings[0].target == f"//{host}/gone"
    assert [request for request in Handler.requests if request[1] == "/gone"] == []
