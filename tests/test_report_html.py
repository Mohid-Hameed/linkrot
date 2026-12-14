import json
import re

from linkrot.cli import main
from linkrot.report_html import format_html
from tests.helpers import write_site
from tests.test_cli import SAMPLE_SITE


def run_html(tmp_path, capsys, *args):
    report = tmp_path / "report.html"
    code = main(["check", *args, "--html", str(report)])
    return code, capsys.readouterr(), report.read_text(encoding="utf-8")


def test_sample_site_report_is_written_and_announced(tmp_path, capsys):
    code, captured, page = run_html(tmp_path, capsys, str(SAMPLE_SITE), "--exit-zero")
    assert code == 0
    assert f"report written: {tmp_path / 'report.html'}" in captured.out
    assert 'id="internal"' in page and 'id="external"' in page
    assert "<h3>index.html (2 problems)</h3>" in page
    assert "guide.html#instal" in page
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


def test_hostile_link_text_is_escaped(tmp_path, capsys):
    write_site(
        tmp_path / "site",
        {"a.html": '<a href="<script>alert(1)</script>.html">x</a>'},
    )
    _, _, page = run_html(tmp_path, capsys, str(tmp_path / "site"))
    assert "<script" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;.html" in page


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
