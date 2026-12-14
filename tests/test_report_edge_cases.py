import json
import re

from linkrot.cli import main
from tests.helpers import write_site
from tests.test_cli import SAMPLE_SITE


def run_json(capsys, *args):
    code = main(["check", *args, "--format", "json"])
    return code, json.loads(capsys.readouterr().out)


def run_html(tmp_path, capsys, *args):
    report = tmp_path / "report.html"
    code = main(["check", *args, "--html", str(report)])
    return code, capsys.readouterr(), report.read_text(encoding="utf-8")


def test_empty_directory_gives_zero_counts_in_json_and_html(tmp_path, capsys):
    site = tmp_path / "site"
    site.mkdir()
    report = tmp_path / "report.html"

    code = main(["check", str(site), "--format", "json", "--html", str(report)])

    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out) == {
        "scanned": 0,
        "broken": [],
        "summary": {"problems": 0, "by_kind": {}},
    }
    page = report.read_text(encoding="utf-8")
    assert "0 files scanned" in page
    assert 'aria-label="0 problems found"' in page
    assert page.count("No broken links.") == 2


def test_unicode_and_spaces_round_trip_exactly_through_json_and_html(tmp_path, capsys):
    site = tmp_path / "site"
    write_site(site, {"häzy dir/ünï page.html": '<a href="日本 語/ñ.html">x</a>'})
    report = tmp_path / "report.html"

    code = main(["check", str(site), "--format", "json", "--html", str(report)])

    assert code == 1
    [finding] = json.loads(capsys.readouterr().out)["broken"]
    assert finding["file"] == "häzy dir/ünï page.html"
    assert finding["target"] == "日本 語/ñ.html"
    page = report.read_text(encoding="utf-8")
    assert "<h3>häzy dir/ünï page.html (1 problem)</h3>" in page
    assert "日本 語/ñ.html" in page


def test_ampersand_and_markup_in_the_scan_root_name_are_escaped_in_html(tmp_path, capsys):
    root = tmp_path / "a&b <i>docs"
    write_site(root, {"a.html": '<a href="gone.html">x</a>'})

    _, _, page = run_html(tmp_path, capsys, str(root))

    assert "<i>" not in page
    assert "a&amp;b &lt;i&gt;docs" in page


def test_thousands_of_findings_keep_count_and_order_in_json_and_html(tmp_path, capsys):
    count = 3000
    links = "\n".join(f'<a href="missing-{number}.html">x</a>' for number in range(count))
    write_site(tmp_path / "site", {"big.html": links})
    report = tmp_path / "report.html"

    code = main(["check", str(tmp_path / "site"), "--format", "json", "--html", str(report)])

    assert code == 1
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["summary"] == {"problems": count, "by_kind": {"broken link": count}}
    assert [entry["line"] for entry in parsed["broken"]] == list(range(1, count + 1))
    assert [entry["target"] for entry in parsed["broken"]][:2] == [
        "missing-0.html",
        "missing-1.html",
    ]
    page = report.read_text(encoding="utf-8")
    assert page.count('<td class="line">') == count
    assert f"<h3>big.html ({count} problems)</h3>" in page


def test_very_long_target_survives_json_and_html_unchanged(tmp_path, capsys):
    target = "x" * 200_000 + ".html"
    write_site(tmp_path / "site", {"a.html": f'<a href="{target}">x</a>'})
    report = tmp_path / "report.html"

    main(["check", str(tmp_path / "site"), "--format", "json", "--html", str(report)])

    [finding] = json.loads(capsys.readouterr().out)["broken"]
    assert finding["target"] == target
    assert f'<td class="target">{target}</td>' in report.read_text(encoding="utf-8")


def test_identical_links_are_each_reported_and_not_merged(tmp_path, capsys):
    write_site(
        tmp_path / "site",
        {
            "a.html": '<a href="gone.html">1</a><a href="gone.html">2</a>',
            "b.html": '<a href="gone.html">3</a>',
        },
    )
    report = tmp_path / "report.html"

    main(["check", str(tmp_path / "site"), "--format", "json", "--html", str(report)])

    broken = json.loads(capsys.readouterr().out)["broken"]
    assert [(entry["file"], entry["line"]) for entry in broken] == [
        ("a.html", 1),
        ("a.html", 1),
        ("b.html", 1),
    ]
    page = report.read_text(encoding="utf-8")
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


def test_relative_html_path_is_announced_exactly_as_given(capsys):
    code = main(["check", str(SAMPLE_SITE), "--exit-zero", "--html", "report.html"])

    assert code == 0
    assert "report written: report.html" in capsys.readouterr().out
