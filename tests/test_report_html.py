import json
import re

import pytest

from linkrot.cli import main
from linkrot.report_html import format_html
from tests.helpers import needs_permissions, run_html, write_site
from tests.test_cli import SAMPLE_SITE


def test_sample_site_report_is_written_and_announced(tmp_path, capsys):
    code, captured, page = run_html(tmp_path, capsys, str(SAMPLE_SITE), "--exit-zero")
    assert code == 0
    assert f"report written: {tmp_path / 'report.html'}" in captured.out
    assert 'id="internal"' in page and 'id="external"' in page
    assert "<h3>index.html (1 problem)</h3>" in page
    assert "guide.html#instal" in page
    assert "missing.html" not in page
    assert "No broken links." in page  # the external section: nothing was checked


def test_findings_are_grouped_under_one_heading_per_file(tmp_path, capsys):
    write_site(
        tmp_path / "site",
        {
            "a.html": '<a href="x.html">1</a><a href="y.html">2</a>',
            "b.html": '<a href="z.html">3</a>',
        },
    )
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert page.count("<h3>a.html") == 1
    assert "<h3>a.html (2 problems)</h3>" in page
    assert "<h3>b.html (1 problem)</h3>" in page


@pytest.mark.parametrize(
    ("page", "raw", "escaped"),
    [
        ("a.html", '<a href="<script>alert(1)</script>.html">x</a>', "&lt;script&gt;alert(1)"),
        ("a.md", "[t](<../<img src=x onerror=alert(1)>.md>)\n", "&lt;../&lt;img"),
    ],
)
def test_hostile_link_text_is_escaped(tmp_path, capsys, page, raw, escaped):
    write_site(tmp_path / "site", {page: raw})
    _, _, report = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert "<script" not in report
    assert "<img" not in report
    assert escaped in report


def test_markup_in_a_file_name_is_escaped(tmp_path, capsys):
    write_site(tmp_path / "site", {"<i>.html": '<a href="gone.html">x</a>'})
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert "<i>" not in page
    assert "&lt;i&gt;.html" in page


def test_quotes_in_a_target_are_escaped(tmp_path, capsys):
    write_site(tmp_path / "docs", {"a.md": '[x](<a"onmouseover=alert(1)>.md)\n'})
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "docs"))
    assert 'a"onmouseover' not in page
    assert "a&quot;onmouseover" in page


def test_report_has_no_external_asset_references(tmp_path):
    page = format_html(0, [], tmp_path)
    assert not re.search(r"""(?:src|href)\s*=\s*["']?\s*(?:https?:)?//""", page)
    assert "<script" not in page
    assert "<link" not in page
    assert "@import" not in page
    assert "url(" not in page


def test_clean_site_report_shows_empty_sections(tmp_path, capsys):
    write_site(tmp_path / "site", {"a.html": '<h1 id="t">t</h1><a href="#t">t</a>'})
    code, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert code == 0
    assert page.count("No broken links.") == 2
    assert 'aria-label="0 problems found"' in page


def test_external_failures_go_in_the_external_section(tmp_path, capsys, server):
    write_site(tmp_path / "site", {"a.html": f'<a href="{server}/missing">x</a>'})
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"), "--external", "--no-cache")
    external_part = page.split('id="external"')[1]
    assert f"{server}/missing" in external_part
    assert "<td>404</td>" in external_part


def test_html_with_json_format_keeps_stdout_pure_json(tmp_path, capsys):
    report = tmp_path / "r.html"
    main(["check", str(SAMPLE_SITE), "--format", "json", "--exit-zero", "--html", str(report)])
    captured = capsys.readouterr()
    assert json.loads(captured.out)["scanned"] > 0
    assert f"report written: {report}" in captured.err


def test_unwritable_report_path_exits_two(tmp_path, capsys):
    code = main(["check", str(SAMPLE_SITE), "--html", str(tmp_path / "missing" / "r.html")])
    assert code == 2
    assert "cannot write" in capsys.readouterr().err


def test_empty_directory_reports_zero_files_and_empty_sections(tmp_path, capsys):
    (tmp_path / "site").mkdir()
    code, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert code == 0
    assert "0 files scanned" in page
    assert 'aria-label="0 problems found"' in page
    assert page.count("No broken links.") == 2


def test_unicode_and_spaces_in_names_are_kept(tmp_path, capsys):
    write_site(tmp_path / "site", {"häzy dir/ünï page.html": '<a href="日本 語/ñ.html">x</a>'})
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert "<h3>häzy dir/ünï page.html (1 problem)</h3>" in page
    assert "日本 語/ñ.html" in page


def test_ampersand_and_markup_in_the_scan_root_name_are_escaped(tmp_path, capsys):
    root = tmp_path / "a&b <i>docs"
    write_site(root, {"a.html": '<a href="gone.html">x</a>'})
    _, _, page = run_html(tmp_path, capsys, str(root))
    assert "<i>" not in page
    assert "a&amp;b &lt;i&gt;docs" in page


def test_thousands_of_findings_keep_their_count(tmp_path, capsys):
    count = 3000
    links = "\n".join(f'<a href="missing-{number}.html">x</a>' for number in range(count))
    write_site(tmp_path / "site", {"big.html": links})
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert page.count('<td class="line">') == count
    assert f"<h3>big.html ({count} problems)</h3>" in page


def test_very_long_target_is_unchanged(tmp_path, capsys):
    target = "x" * 200_000 + ".html"
    write_site(tmp_path / "site", {"a.html": f'<a href="{target}">x</a>'})
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert f'<td class="target">{target}</td>' in page


def test_identical_links_are_each_listed(tmp_path, capsys):
    write_site(
        tmp_path / "site",
        {
            "a.html": '<a href="gone.html">1</a><a href="gone.html">2</a>',
            "b.html": '<a href="gone.html">3</a>',
        },
    )
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert "<h3>a.html (2 problems)</h3>" in page
    assert page.count('<td class="target">gone.html</td>') == 3


def test_file_with_internal_and_external_problems_appears_in_both_sections(
    tmp_path, capsys, server
):
    write_site(
        tmp_path / "site",
        {"a.html": f'<a href="gone.html">1</a><a href="{server}/missing">2</a>'},
    )

    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"), "--external", "--no-cache")

    internal_part, external_part = re.split(r'<h2 id="external">', page)
    assert "<h3>a.html (1 problem)</h3>" in internal_part
    assert "<h3>a.html (1 problem)</h3>" in external_part
    assert "gone.html" in internal_part and "gone.html" not in external_part
    assert f"{server}/missing" in external_part and f"{server}/missing" not in internal_part


def test_relative_html_path_is_announced_exactly_as_given(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = main(["check", str(SAMPLE_SITE), "--exit-zero", "--html", "report.html"])

    assert code == 0
    assert "report written: report.html" in capsys.readouterr().out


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
