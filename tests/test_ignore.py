import json

import pytest

from linkrot.cli import main
from linkrot.resolver import compile_ignore, resolve_internal
from linkrot.scanner import scan_documents
from tests.helpers import hits, run_json, write_site


def write_config(directory, body):
    (directory / "pyproject.toml").write_text(f"[tool.linkrot]\n{body}\n", encoding="utf-8")


def resolve_with(root, *patterns):
    return resolve_internal(root, scan_documents(root), compile_ignore(patterns))


def test_ignored_link_is_not_reported_and_is_counted(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="missing.html">a</a><a href="gone.html">b</a>'})
    resolution = resolve_with(tmp_path, r"missing\.html")
    assert [finding.target for finding in resolution.findings] == ["gone.html"]
    assert resolution.ignored_by_pattern == 1


def test_pattern_is_matched_anywhere_in_the_raw_href(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="../old/missing.html#x">a</a>'})
    assert resolve_with(tmp_path, r"missing\.html").findings == []


def test_pattern_can_silence_a_broken_anchor(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="#nope">a</a>'})
    resolution = resolve_with(tmp_path, "#nope$")
    assert resolution.findings == []
    assert resolution.ignored_by_pattern == 1


def test_ignored_external_link_is_not_counted_as_external(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="https://example.com/a">a</a>'})
    resolution = resolve_with(tmp_path, r"example\.com")
    assert (resolution.external_links, resolution.ignored_by_pattern) == (0, 1)


def test_exclude_glob_skips_files_relative_to_the_scanned_directory(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": "<p>ok</p>",
            "drafts/a.html": "<p>a</p>",
            "drafts/deep/b.md": "# b",
            "notes.draft.md": "# n",
        },
    )
    names = [
        document.path.relative_to(tmp_path).as_posix()
        for document in scan_documents(tmp_path, ["drafts/*", "*.draft.md"])
    ]
    assert names == ["index.html"]


def test_ignore_flag_can_repeat_and_text_summary_shows_the_count(tmp_path, capsys):
    write_site(
        tmp_path,
        {"index.html": '<a href="a.html">a</a><a href="b.html">b</a><a href="c.html">c</a>'},
    )
    code = main(["check", str(tmp_path), "--ignore", r"a\.html", "--ignore", r"b\.html"])
    lines = capsys.readouterr().out.splitlines()
    assert code == 1
    assert lines == ["index.html:1  broken link  c.html", "1 problem (1 broken link)", "ignored: 2"]


def test_clean_run_still_shows_the_ignored_count(tmp_path, capsys):
    write_site(tmp_path, {"index.html": '<a href="missing.html">a</a>'})
    assert main(["check", str(tmp_path), "--ignore", "missing"]) == 0
    assert capsys.readouterr().out.splitlines() == ["no problems", "ignored: 1"]


def test_no_ignored_line_when_nothing_matched(tmp_path, capsys):
    write_site(tmp_path, {"index.html": "<p>hi</p>"})
    main(["check", str(tmp_path), "--ignore", "zzz"])
    assert "ignored:" not in capsys.readouterr().out


def test_json_summary_carries_the_ignored_count(tmp_path, capsys):
    write_site(tmp_path, {"index.html": '<a href="missing.html">a</a>'})
    code, report = run_json(capsys, str(tmp_path), "--ignore", "missing")
    assert code == 0
    assert report["summary"] == {"problems": 0, "by_kind": {}, "ignored": 1}


def test_config_ignore_is_found_from_the_scanned_path_and_cli_adds_to_it(tmp_path, capsys):
    write_config(tmp_path, "ignore = ['a\\.html']")
    site = tmp_path / "site"
    write_site(site, {"index.html": '<a href="a.html">a</a><a href="b.html">b</a>'})
    assert main(["check", str(site), "--ignore", r"b\.html"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "ignored: 2"


def test_config_exclude_skips_files(tmp_path, capsys):
    write_config(tmp_path, 'exclude = ["drafts/*"]')
    write_site(
        tmp_path / "site",
        {"index.html": "<p>ok</p>", "drafts/a.html": '<a href="missing.html">a</a>'},
    )
    assert main(["check", str(tmp_path / "site")]) == 0
    assert "1 file scanned" in capsys.readouterr().err


def test_config_can_turn_external_checks_on(tmp_path, capsys, server):
    write_config(tmp_path, "external = true\nretries = 0")
    write_site(tmp_path / "site", {"index.html": f'<a href="{server}/ok">a</a>'})
    assert main(["check", str(tmp_path / "site"), "--no-cache"]) == 0
    assert len(hits("/ok")) == 1
    assert "1 external URL " in capsys.readouterr().err


def test_no_external_flag_overrides_config_and_makes_no_requests(tmp_path, capsys, server):
    write_config(tmp_path, "external = true\nretries = 0")
    write_site(tmp_path / "site", {"index.html": f'<a href="{server}/ok">a</a>'})
    assert main(["check", str(tmp_path / "site"), "--no-external", "--no-cache"]) == 0
    assert hits("/ok") == []
    assert "1 external link not checked" in capsys.readouterr().err


def test_ignored_external_url_is_never_requested(tmp_path, capsys, server):
    write_site(
        tmp_path,
        {"index.html": f'<a href="{server}/skip">a</a><a href="{server}/ok">b</a>'},
    )
    assert main(["check", str(tmp_path), "--external", "--no-cache", "--ignore", "/skip"]) == 0
    assert hits("/skip") == []
    assert len(hits("/ok")) == 1
    assert "ignored: 1" in capsys.readouterr().out.splitlines()


def test_cli_flag_overrides_config_value(tmp_path, server):
    write_config(tmp_path, "retries = 5")
    write_site(tmp_path / "site", {"index.html": f'<a href="{server}/boom">a</a>'})
    main(["check", str(tmp_path / "site"), "--external", "--no-cache", "--retries", "0"])
    assert len(hits("/boom")) == 1


@pytest.mark.parametrize(
    ("body", "message"),
    [('ignore = ["("]', "invalid regex"), ("per_host = 0", "per_host")],
)
def test_bad_config_exits_two_with_message(tmp_path, capsys, body, message):
    write_config(tmp_path, body)
    write_site(tmp_path / "site", {"index.html": "<p>x</p>"})
    assert main(["check", str(tmp_path / "site"), "--exit-zero"]) == 2
    assert message in capsys.readouterr().err


def test_bad_ignore_flag_regex_exits_two(tmp_path, capsys):
    write_site(tmp_path, {"index.html": "<p>x</p>"})
    assert main(["check", str(tmp_path), "--ignore", "("]) == 2
    assert "invalid --ignore regex" in capsys.readouterr().err


def test_unknown_config_key_warns_and_runs(tmp_path, capsys):
    write_config(tmp_path, "surprise = 1")
    write_site(tmp_path / "site", {"index.html": "<p>x</p>"})
    assert main(["check", str(tmp_path / "site")]) == 0
    assert "unknown key" in capsys.readouterr().err


def test_json_output_stays_parseable_with_config_warnings(tmp_path, capsys):
    write_config(tmp_path, "surprise = 1")
    write_site(tmp_path / "site", {"index.html": "<p>x</p>"})
    main(["check", str(tmp_path / "site"), "--format", "json"])
    assert json.loads(capsys.readouterr().out)["scanned"] == 1
