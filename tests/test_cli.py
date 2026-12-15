from pathlib import Path

from linkrot.cli import main
from tests.helpers import write_site
from tests.http_server import Handler

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
SAMPLE_SITE = SAMPLES / "site"
SAMPLE_DOCS = SAMPLES / "docs"


def test_clean_site_exits_zero(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<a href='b.html#intro'>b</a>")
    (tmp_path / "b.html").write_text("<h1 id='intro'>b</h1>")

    assert main(["check", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert "no problems" in captured.out
    assert "2 files scanned" in captured.err


def test_problems_exit_one_with_lines_and_summary(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<a href='gone.html'>x</a>\n<a href='#nope'>y</a>")

    assert main(["check", str(tmp_path)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "index.html:1  broken link  gone.html",
        "index.html:2  broken anchor  #nope",
        "2 problems (1 broken link, 1 broken anchor)",
    ]


def test_single_problem_summary_is_singular(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<a href='gone.html'>x</a>")

    main(["check", str(tmp_path)])
    assert capsys.readouterr().out.splitlines()[-1] == "1 problem (1 broken link)"


def test_exit_zero_flag_still_prints_problems(capsys):
    assert main(["check", str(SAMPLE_SITE), "--exit-zero"]) == 0
    assert "broken anchor" in capsys.readouterr().out


def test_sample_site_config_ignores_the_missing_page(capsys):
    assert main(["check", str(SAMPLE_SITE), "--exit-zero"]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == [
        "index.html:13  broken anchor  guide.html#instal",
        "1 problem (1 broken anchor)",
        "ignored: 1",
    ]


def test_sample_docs_report_one_missing_heading(capsys):
    assert main(["check", str(SAMPLE_DOCS), "--exit-zero"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "README.md:3  missing heading  setup.md#instalation",
        "1 problem (1 missing heading)",
    ]


def test_check_rejects_missing_directory(tmp_path, capsys):
    assert main(["check", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_external_section_follows_internal_findings(tmp_path, capsys, server):
    write_site(
        tmp_path,
        {
            "index.html": (
                f'<a href="missing.html">a</a>\n<a href="{server}/ok">b</a>\n'
                f'<a href="{server}/gone#part">c</a>\n'
            )
        },
    )
    assert main(["check", str(tmp_path), "--external"]) == 1
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert lines[0] == "index.html:1  broken link  missing.html"
    assert lines[lines.index("External") + 1] == f"index.html:3  external 404  {server}/gone#part"
    assert "2 external URLs" in captured.err


def test_external_links_are_not_requested_without_the_flag(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/gone">c</a>'})
    assert main(["check", str(tmp_path)]) == 0
    assert "External" not in capsys.readouterr().out
    assert Handler.requests == []


def test_external_failures_respect_exit_zero_and_clean_run_exits_zero(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/gone">c</a>'})
    assert main(["check", str(tmp_path), "--external", "--exit-zero"]) == 0
    assert "external 404" in capsys.readouterr().out
    write_site(tmp_path, {"index.html": f'<a href="{server}/ok">c</a>'})
    assert main(["check", str(tmp_path), "--external"]) == 0


def test_retries_option_limits_retries_for_the_run(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f'<a href="{server}/boom">c</a>'})
    main(["check", str(tmp_path), "--external", "--retries", "0"])
    assert "external 503" in capsys.readouterr().out
    assert len(Handler.requests) == 1
