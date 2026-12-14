import pytest

from linkrot.cli import main
from tests.helpers import needs_permissions, run_json, write_site
from tests.test_cli import SAMPLE_SITE


def test_sample_site_json_lists_each_finding(capsys):
    code, report = run_json(capsys, str(SAMPLE_SITE))

    assert code == 1
    assert report == {
        "scanned": 3,
        "broken": [
            {
                "file": "index.html",
                "line": 12,
                "kind": "broken link",
                "target": "missing.html",
                "detail": "target file not found",
            },
            {
                "file": "index.html",
                "line": 13,
                "kind": "broken anchor",
                "target": "guide.html#instal",
                "detail": "target page has no element with this id or name",
            },
        ],
        "summary": {"problems": 2, "by_kind": {"broken link": 1, "broken anchor": 1}, "ignored": 0},
    }


def test_clean_site_json_is_empty_and_exits_zero(tmp_path, capsys):
    write_site(tmp_path, {"index.html": "<h1 id='top'>x</h1><a href='#top'>t</a>"})

    code, report = run_json(capsys, str(tmp_path))

    assert code == 0
    assert report == {
        "scanned": 1,
        "broken": [],
        "summary": {"problems": 0, "by_kind": {}, "ignored": 0},
    }


def test_json_with_exit_zero_still_reports_problems(capsys):
    code, report = run_json(capsys, str(SAMPLE_SITE), "--exit-zero")

    assert code == 0
    assert report["summary"]["problems"] == 2


def test_json_includes_external_failures_with_their_reason(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f"<a href='{server}/gone'>gone</a>"})

    code, report = run_json(capsys, str(tmp_path), "--external", "--no-cache")

    assert code == 1
    [finding] = report["broken"]
    assert finding["kind"] == "external"
    assert finding["detail"] == "404"
    assert finding["target"] == f"{server}/gone"


def test_empty_directory_gives_zero_counts(tmp_path, capsys):
    code, report = run_json(capsys, str(tmp_path))

    assert code == 0
    assert report == {
        "scanned": 0,
        "broken": [],
        "summary": {"problems": 0, "by_kind": {}, "ignored": 0},
    }


def test_unicode_and_spaces_round_trip_exactly(tmp_path, capsys):
    write_site(tmp_path, {"häzy dir/ünï page.html": '<a href="日本 語/ñ.html">x</a>'})

    code, report = run_json(capsys, str(tmp_path))

    assert code == 1
    [finding] = report["broken"]
    assert finding["file"] == "häzy dir/ünï page.html"
    assert finding["target"] == "日本 語/ñ.html"


def test_thousands_of_findings_keep_count_and_order(tmp_path, capsys):
    count = 3000
    links = "\n".join(f'<a href="missing-{number}.html">x</a>' for number in range(count))
    write_site(tmp_path, {"big.html": links})

    code, report = run_json(capsys, str(tmp_path))

    assert code == 1
    assert report["summary"] == {"problems": count, "by_kind": {"broken link": count}, "ignored": 0}
    assert [entry["line"] for entry in report["broken"]] == list(range(1, count + 1))
    assert [entry["target"] for entry in report["broken"]][:2] == [
        "missing-0.html",
        "missing-1.html",
    ]


def test_very_long_target_is_unchanged(tmp_path, capsys):
    target = "x" * 200_000 + ".html"
    write_site(tmp_path, {"a.html": f'<a href="{target}">x</a>'})

    _, report = run_json(capsys, str(tmp_path))

    [finding] = report["broken"]
    assert finding["target"] == target


def test_identical_links_are_each_reported_and_not_merged(tmp_path, capsys):
    write_site(
        tmp_path,
        {
            "a.html": '<a href="gone.html">1</a><a href="gone.html">2</a>',
            "b.html": '<a href="gone.html">3</a>',
        },
    )

    _, report = run_json(capsys, str(tmp_path))

    assert [(entry["file"], entry["line"]) for entry in report["broken"]] == [
        ("a.html", 1),
        ("a.html", 1),
        ("b.html", 1),
    ]


@pytest.mark.parametrize("report_format", ["xml", "JSON", "html", ""])
def test_unknown_format_exits_two_without_scanning_output(report_format, capsys):
    with pytest.raises(SystemExit) as raised:
        main(["check", str(SAMPLE_SITE), "--format", report_format])

    captured = capsys.readouterr()
    assert raised.value.code == 2
    assert "invalid choice" in captured.err
    assert captured.out == ""


def test_missing_directory_prints_no_json_and_writes_no_report(tmp_path, capsys):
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
def test_unreadable_page_prints_no_partial_report(tmp_path, capsys):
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
    (tmp_path / "a.html").write_bytes(b'<a href="a\x00b.html">x</a><a href="x/\x00#top">y</a>')
    (tmp_path / "b.md").write_bytes(b"[x](a\x00b.md) and [y](%00.md#top)\n")

    code, report = run_json(capsys, str(tmp_path))

    assert code == 1
    assert report["summary"]["problems"] == len(report["broken"]) >= 3
    assert "Traceback" not in capsys.readouterr().err


def test_report_saved_inside_the_scanned_site_does_not_change_the_findings(tmp_path, capsys):
    write_site(tmp_path, {"index.html": '<a href="gone.html">x</a><a href="#nowhere">y</a>'})
    saved_report = str(tmp_path / "report.html")

    _, first = run_json(capsys, str(tmp_path), "--html", saved_report)
    code, second = run_json(capsys, str(tmp_path), "--html", saved_report)

    assert code == 1
    assert second["scanned"] == first["scanned"] + 1
    assert second["broken"] == first["broken"]
