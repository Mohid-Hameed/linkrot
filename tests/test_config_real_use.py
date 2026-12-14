"""Run the real program on a repository laid out the way a user keeps it.

The settings live in the repository's pyproject.toml, the built site is a subdirectory, and
linkrot is started from the repository root, as in a CI job.
"""

import json
import subprocess
import sys

import pytest

from tests.helpers import cache_counts, hits, write_site

BLOG_CONFIG = """\
[project]
name = "blog"

[tool.linkrot]
ignore = ["^https://twitter\\\\.com/", "legacy/"]
exclude = ["drafts/*", "*.draft.md"]
future_option = true
"""

BLOG_PAGES = {
    "build/index.html": (
        '<h1 id="welcome">Welcome</h1>\n'
        '<a href="docs/">docs</a>\n'
        '<a href="docs/#intro">intro</a>\n'
        '<a href="docs/#outro">outro</a>\n'
        '<a href="legacy/old.html">old</a>\n'
        '<a href="https://twitter.com/blog">tweets</a>\n'
        '<a href="drafts/post.html">draft</a>\n'
        '<a href="gone.html">gone</a>\n'
    ),
    "build/docs/index.html": (
        '<h2 id="intro">Intro</h2>\n'
        '<a href="../index.html#welcome">up</a>\n'
        '<img src="/legacy/logo.png">\n'
    ),
    "build/drafts/post.html": '<a href="nowhere.html">never scanned</a>\n',
    "build/wip.draft.md": "# WIP\n[bad](#nope)\n",
}


def run_linkrot(cwd, *args):
    return subprocess.run(
        [sys.executable, "-m", "linkrot", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        timeout=60,
    )


@pytest.fixture
def blog(tmp_path):
    (tmp_path / "pyproject.toml").write_text(BLOG_CONFIG, encoding="utf-8")
    write_site(tmp_path, BLOG_PAGES)
    return tmp_path


def test_blog_run_reports_only_what_the_config_leaves_in(blog):
    run = run_linkrot(blog, "check", "build")
    assert run.stdout == (
        "index.html:4  broken anchor  docs/#outro\n"
        "index.html:8  broken link  gone.html\n"
        "2 problems (1 broken anchor, 1 broken link)\n"
        "ignored: 3\n"
    )
    assert run.returncode == 1
    assert "unknown key in [tool.linkrot]: future_option" in run.stderr


def test_json_and_html_reports_agree_with_the_text_run(blog):
    report = blog / "report.html"
    run = run_linkrot(
        blog, "check", "build", "--format", "json", "--ignore", r"gone\.html", "--html", str(report)
    )
    summary = json.loads(run.stdout)
    assert [row["target"] for row in summary["broken"]] == ["docs/#outro"]
    assert summary["summary"] == {"problems": 1, "by_kind": {"broken anchor": 1}, "ignored": 4}
    assert summary["scanned"] == 2
    page = report.read_text(encoding="utf-8")
    assert "docs/#outro" in page
    assert "gone.html" not in page
    assert "legacy/old.html" not in page


def test_config_above_a_pyproject_without_the_table_still_applies(blog):
    (blog / "build" / "pyproject.toml").write_text('[project]\nname = "site"\n', encoding="utf-8")
    run = run_linkrot(blog / "build", "check", ".")
    assert run.stdout.endswith("2 problems (1 broken anchor, 1 broken link)\nignored: 3\n")


def test_markdown_docs_use_the_same_settings(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.linkrot]\nignore = ["setup\\\\.md#legacy"]\nexclude = ["internal/*"]\n',
        encoding="utf-8",
    )
    write_site(
        tmp_path,
        {
            "docs/README.md": (
                "# Docs\n[old](setup.md#legacy)\n[new](setup.md#install-1)\n[bad](setup.md#nope)\n"
            ),
            "docs/setup.md": "# Setup\n## Install\n## Install\n",
            "docs/internal/notes.md": "[x](missing.md)\n",
        },
    )
    run = run_linkrot(tmp_path, "check", "docs")
    assert run.stdout == (
        "README.md:4  missing heading  setup.md#nope\n1 problem (1 missing heading)\nignored: 1\n"
    )
    assert run.returncode == 1


def test_ignored_and_excluded_urls_are_never_requested_and_the_rest_is_cached(tmp_path, server):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.linkrot]\n"
        "external = true\n"
        "retries = 0\n"
        'ignore = ["/gone$"]\n'
        'exclude = ["drafts/*"]\n',
        encoding="utf-8",
    )
    write_site(
        tmp_path,
        {
            "site/index.html": (
                f'<a href="{server}/ok">ok</a>\n'
                f'<a href="{server}/gone">gone</a>\n'
                f'<a href="{server}/boom">boom</a>\n'
            ),
            "site/drafts/wip.html": f'<a href="{server}/busy">draft</a>\n',
        },
    )
    first = run_linkrot(tmp_path, "check", "site")
    assert first.stdout == (
        "no problems\nignored: 1\n\nExternal\n"
        f"index.html:3  external 503  {server}/boom\n1 problem (1 external 503)\n"
    )
    assert cache_counts(first.stderr) == (0, 2)
    assert hits("/gone") == [] and hits("/busy") == []

    second = run_linkrot(tmp_path, "check", "site")
    assert cache_counts(second.stderr) == (1, 1)
    assert len(hits("/ok")) == 1


@pytest.mark.parametrize(
    ("config_line", "flags"),
    [("retries = 0", []), ("retries = 6", ["--retries", "0"])],
)
def test_retry_budget_comes_from_the_flag_when_given_else_the_config(
    tmp_path, server, config_line, flags
):
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.linkrot]\nexternal = true\n{config_line}\n", encoding="utf-8"
    )
    write_site(tmp_path, {"site/index.html": f'<a href="{server}/boom">boom</a>\n'})
    run = run_linkrot(tmp_path, "check", "site", "--no-cache", *flags)
    assert f"external 503  {server}/boom" in run.stdout
    assert len(hits("/boom")) == 1


def test_timeout_from_the_config_applies_until_a_flag_overrides_it(tmp_path, server):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.linkrot]\nexternal = true\nretries = 0\ntimeout = 0.2\n", encoding="utf-8"
    )
    write_site(tmp_path, {"site/index.html": f'<a href="{server}/slow">slow</a>\n'})
    config_only = run_linkrot(tmp_path, "check", "site", "--no-cache")
    assert f"index.html:1  external timed out  {server}/slow" in config_only.stdout
    assert config_only.returncode == 1
    overridden = run_linkrot(tmp_path, "check", "site", "--no-cache", "--timeout", "5")
    assert overridden.stdout.startswith("no problems\n")
    assert overridden.returncode == 0


@pytest.mark.parametrize(("flags", "expected"), [([], (0, 1)), (["--cache-ttl", "1h"], (1, 0))])
def test_cache_ttl_from_the_config_applies_until_a_flag_overrides_it(
    tmp_path, server, flags, expected
):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.linkrot]\nexternal = true\ncache_ttl = 0\n", encoding="utf-8"
    )
    write_site(tmp_path, {"site/index.html": f'<a href="{server}/ok">ok</a>\n'})
    run_linkrot(tmp_path, "check", "site", "--cache-ttl", "1h")
    second = run_linkrot(tmp_path, "check", "site", *flags)
    assert cache_counts(second.stderr) == expected
