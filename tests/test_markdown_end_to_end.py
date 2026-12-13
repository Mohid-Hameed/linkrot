from tests.test_end_to_end import run_cli

README = """# Project

See [install](docs/setup.md#installation) and [bad](docs/setup.md#instalation).
[ref link][guide] and <https://example.com/x>.

```sh
[ignored](nope.md)
```

Use `[x](nope2.md)` inline.
[Contributing](CONTRIBUTING.md)
[Top](#project) [Self bad](#projekt)

[guide]: docs/guide.html#intro
"""

SETUP = """# Setup
## Installation
## Installation
[one](#installation-1) [two](#installation-2)
<a id="manual"></a>
[back](../README.md#manual)
"""

GUIDE = '<h1 id="intro">Intro</h1>\n<a href="../README.md#nope">readme</a>\n'


def build_repo(root):
    (root / "docs").mkdir()
    (root / "README.md").write_text(README)
    (root / "docs" / "setup.md").write_text(SETUP)
    (root / "docs" / "guide.html").write_text(GUIDE)


def test_mixed_markdown_and_html_repo_reports_exact_findings(tmp_path):
    build_repo(tmp_path)

    completed = run_cli("check", str(tmp_path))

    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "README.md:3  missing heading  docs/setup.md#instalation",
        "README.md:11  broken link  CONTRIBUTING.md",
        "README.md:12  missing heading  #projekt",
        "docs/guide.html:2  missing heading  ../README.md#nope",
        "docs/setup.md:4  missing heading  #installation-2",
        "docs/setup.md:6  missing heading  ../README.md#manual",
        "6 problems (5 missing headings, 1 broken link)",
    ]
    assert "3 files scanned, 1 external link not checked" in completed.stderr


def test_exit_zero_on_markdown_repo_keeps_output_and_returns_zero(tmp_path):
    build_repo(tmp_path)

    completed = run_cli("check", str(tmp_path), "--exit-zero")

    assert completed.returncode == 0
    assert "missing heading" in completed.stdout


def test_fixed_markdown_repo_is_clean(tmp_path):
    build_repo(tmp_path)
    (tmp_path / "CONTRIBUTING.md").write_text("# Contributing\n")
    (tmp_path / "README.md").write_text(
        README.replace("#instalation", "#installation").replace("#projekt", "#project")
    )
    (tmp_path / "docs" / "setup.md").write_text(
        SETUP.replace("installation-2", "installation").replace("#manual", "#project")
    )
    (tmp_path / "docs" / "guide.html").write_text(GUIDE.replace("#nope", "#project"))

    completed = run_cli("check", str(tmp_path))

    assert completed.stdout.strip() == "no problems"
    assert completed.returncode == 0


def test_sample_docs_via_real_program_print_one_missing_heading():
    from tests.test_end_to_end import SAMPLE_SITE

    completed = run_cli("check", str(SAMPLE_SITE.parent / "docs"), "--exit-zero")

    assert completed.returncode == 0
    lines = completed.stdout.splitlines()
    assert len(lines) == 2
    assert "missing heading  setup.md#instalation" in lines[0]
    assert lines[1] == "1 problem (1 missing heading)"
