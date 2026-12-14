import json
import os

import pytest

from linkrot.cli import main
from tests.helpers import write_site
from tests.test_cli import SAMPLE_SITE

needs_permissions = pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs permission enforcement"
)


@pytest.mark.parametrize("report_format", ["xml", "JSON", "html", ""])
def test_unknown_format_exits_two_without_scanning_output(report_format, capsys):
    with pytest.raises(SystemExit) as raised:
        main(["check", str(SAMPLE_SITE), "--format", report_format])

    captured = capsys.readouterr()
    assert raised.value.code == 2
    assert "invalid choice" in captured.err
    assert captured.out == ""


def test_html_flag_without_a_path_exits_two_with_usage(capsys):
    with pytest.raises(SystemExit) as raised:
        main(["check", str(SAMPLE_SITE), "--html"])

    assert raised.value.code == 2
    assert "--html" in capsys.readouterr().err


@pytest.mark.parametrize("as_directory", ["existing-dir", ""])
def test_html_path_that_is_a_directory_exits_two_and_is_not_announced(
    tmp_path, capsys, as_directory
):
    (tmp_path / "existing-dir").mkdir()
    target = str(tmp_path / as_directory) if as_directory else ""

    code = main(["check", str(SAMPLE_SITE), "--exit-zero", "--html", target])

    captured = capsys.readouterr()
    assert code == 2
    assert "cannot write" in captured.err
    assert "report written" not in captured.out + captured.err
    assert "Traceback" not in captured.err


@needs_permissions
def test_read_only_report_file_is_not_replaced_and_exits_two(tmp_path, capsys):
    report = tmp_path / "report.html"
    report.write_text("previous report", encoding="utf-8")
    report.chmod(0o444)

    code = main(["check", str(SAMPLE_SITE), "--exit-zero", "--html", str(report)])

    captured = capsys.readouterr()
    assert code == 2
    assert "cannot write" in captured.err
    assert "report written" not in captured.out + captured.err
    assert report.read_text(encoding="utf-8") == "previous report"


def test_json_format_on_a_missing_directory_prints_no_json_and_writes_no_report(tmp_path, capsys):
    report = tmp_path / "report.html"

    code = main(
        ["check", str(tmp_path / "nope"), "--format", "json", "--exit-zero", "--html", str(report)]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "not a directory" in captured.err
    assert not report.exists()


@needs_permissions
def test_unreadable_page_with_json_and_html_prints_no_partial_report(tmp_path, capsys):
    site = tmp_path / "site"
    write_site(site, {"index.html": '<a href="gone.html">x</a>', "locked.html": "<p>x</p>"})
    (site / "locked.html").chmod(0)
    report = tmp_path / "report.html"
    try:
        code = main(["check", str(site), "--format", "json", "--html", str(report)])
    finally:
        (site / "locked.html").chmod(0o644)

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "locked.html" in captured.err
    assert not report.exists()


def test_null_bytes_in_link_targets_are_reported_not_a_crash(tmp_path, capsys):
    site = tmp_path / "site"
    (site).mkdir()
    (site / "a.html").write_bytes(b'<a href="a\x00b.html">x</a><a href="x/\x00#top">y</a>')
    (site / "b.md").write_bytes(b"[x](a\x00b.md) and [y](%00.md#top)\n")
    report = tmp_path / "report.html"

    code = main(["check", str(site), "--format", "json", "--html", str(report)])

    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert code == 1
    parsed = json.loads(captured.out)
    assert parsed["summary"]["problems"] == len(parsed["broken"]) >= 3
    assert report.exists()


def test_report_saved_inside_the_scanned_site_does_not_change_the_findings(tmp_path, capsys):
    site = tmp_path / "site"
    write_site(site, {"index.html": '<a href="gone.html">x</a><a href="#nowhere">y</a>'})
    report = site / "report.html"

    main(["check", str(site), "--format", "json", "--html", str(report)])
    first = json.loads(capsys.readouterr().out)
    code = main(["check", str(site), "--format", "json", "--html", str(report)])
    second = json.loads(capsys.readouterr().out)

    assert code == 1
    assert second["scanned"] == first["scanned"] + 1
    assert second["broken"] == first["broken"]
