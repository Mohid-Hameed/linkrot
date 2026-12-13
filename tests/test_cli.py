from pathlib import Path

from linkrot.cli import main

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


def test_sample_docs_report_one_missing_heading(capsys):
    assert main(["check", str(SAMPLE_DOCS), "--exit-zero"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "README.md:3  missing heading  setup.md#instalation",
        "1 problem (1 missing heading)",
    ]


def test_check_rejects_missing_directory(tmp_path, capsys):
    assert main(["check", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err
