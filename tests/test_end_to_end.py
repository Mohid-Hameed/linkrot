import subprocess
import sys
from pathlib import Path

SAMPLE_SITE = Path(__file__).resolve().parent.parent / "samples" / "site"

BLOG_PAGES = {
    "index.html": """<!doctype html>
<html><head>
<link rel="stylesheet" href="/assets/site.css?v=3">
<link rel="icon" href="/assets/missing.ico">
</head><body>
<a href="posts/">Posts</a>
<a href="posts/first.html#intro">First</a>
<a href="posts/first.html#outro">Bad anchor</a>
<img src="assets/logo.png" alt="">
<img src="assets/gone.png" alt="">
<a href="mailto:me@example.com">mail</a>
<a href="tel:+123">tel</a>
<a href="javascript:void(0)">js</a>
<img src="data:image/png;base64,AAAA">
<a href="https://example.com/a">ext</a>
<a href="//cdn.example.com/lib.js">protocol-relative</a>
</body></html>
""",
    "posts/index.html": '<a name="list"></a><a href="../index.html?ref=posts#list">home</a>\n'
    '<a href="first.html?x=1#intro">first</a>\n'
    '<a href="#list">self</a>',
    "posts/first.html": '<h1 id="intro">Intro</h1>\n<a href="/posts/#list">back</a>\n'
    '<a href="/nope/">dead dir</a>',
    "assets/site.css": "body {}",
    "assets/logo.png": "png",
}


def run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, "-m", "linkrot", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def build_blog(root):
    for name, content in BLOG_PAGES.items():
        page = root / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(content)


def test_realistic_blog_reports_exact_findings_and_exit_one(tmp_path):
    build_blog(tmp_path)

    completed = run_cli("check", str(tmp_path))

    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "index.html:4  broken link  /assets/missing.ico",
        "index.html:8  broken anchor  posts/first.html#outro",
        "index.html:10  broken link  assets/gone.png",
        "posts/first.html:3  broken link  /nope/",
        "posts/index.html:1  broken anchor  ../index.html?ref=posts#list",
        "5 problems (3 broken links, 2 broken anchors)",
    ]


def test_realistic_blog_counts_files_and_external_links_on_stderr(tmp_path):
    build_blog(tmp_path)

    completed = run_cli("check", str(tmp_path))

    assert "3 files scanned, 2 external links not checked" in completed.stderr


def test_exit_zero_gives_same_output_with_status_zero(tmp_path):
    build_blog(tmp_path)

    strict = run_cli("check", str(tmp_path))
    lenient = run_cli("check", str(tmp_path), "--exit-zero")

    assert lenient.returncode == 0
    assert lenient.stdout == strict.stdout


def test_sample_site_via_real_program_prints_broken_anchor():
    completed = run_cli("check", str(SAMPLE_SITE), "--exit-zero")

    assert completed.returncode == 0
    assert completed.stdout.splitlines() == [
        "index.html:12  broken link  missing.html",
        "index.html:13  broken anchor  guide.html#instal",
        "2 problems (1 broken link, 1 broken anchor)",
    ]
    assert "1 external link not checked, 1 ignored" in completed.stderr


def test_relative_root_argument_gives_same_paths(tmp_path):
    build_blog(tmp_path)

    completed = run_cli("check", ".", cwd=tmp_path)

    assert completed.stdout.splitlines()[0] == "index.html:4  broken link  /assets/missing.ico"


def test_scanning_a_subdirectory_treats_it_as_the_root(tmp_path):
    build_blog(tmp_path)

    completed = run_cli("check", str(tmp_path / "posts"))

    assert completed.stdout.splitlines() == [
        "first.html:2  broken link  /posts/#list",
        "first.html:3  broken link  /nope/",
        "index.html:1  broken link  ../index.html?ref=posts#list",
        "3 problems (3 broken links)",
    ]


def test_clean_site_prints_no_problems_and_exits_zero(tmp_path):
    (tmp_path / "index.html").write_text('<a href="docs/#top">d</a>')
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.html").write_text('<p id="top"></p>')

    completed = run_cli("check", str(tmp_path))

    assert completed.returncode == 0
    assert completed.stdout.strip() == "no problems"
