from linkrot.cli import main
from tests.helpers import hits, write_site


def write_config(directory, body):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "pyproject.toml").write_text(f"[tool.linkrot]\n{body}\n", encoding="utf-8")


def stdout_lines(capsys):
    return capsys.readouterr().out.splitlines()


def test_every_occurrence_of_an_ignored_href_is_counted(tmp_path, capsys):
    repeated = '<a href="gone.html">x</a>'
    write_site(
        tmp_path,
        {"a.html": repeated * 3, "b.html": f"{repeated}\n{repeated}\n"},
    )
    assert main(["check", str(tmp_path), "--ignore", r"gone\.html"]) == 0
    assert stdout_lines(capsys) == ["no problems", "ignored: 5"]


def test_empty_pattern_ignores_every_link_and_nothing_is_requested(tmp_path, capsys, server):
    links = ["gone.html", "#nope", f"{server}/ok"]
    write_site(tmp_path, {"index.html": "".join(f'<a href="{href}">x</a>' for href in links)})
    code = main(["check", str(tmp_path), "--external", "--no-cache", "--ignore", ""])
    assert code == 0
    assert stdout_lines(capsys) == ["no problems", "ignored: 3", "", "External", "no problems"]
    assert hits("/ok") == []


def test_pattern_is_matched_against_the_href_as_written_not_its_decoded_form(tmp_path, capsys):
    write_site(
        tmp_path,
        {"index.html": '<a href="café.html">a</a><a href="caf%C3%A9.html">b</a>'},
    )
    main(["check", str(tmp_path), "--ignore", "café", "--exit-zero"])
    assert stdout_lines(capsys) == [
        "index.html:1  broken link  caf%C3%A9.html",
        "1 problem (1 broken link)",
        "ignored: 1",
    ]
    main(["check", str(tmp_path), "--ignore", "%C3%A9", "--exit-zero"])
    assert stdout_lines(capsys) == [
        "index.html:1  broken link  café.html",
        "1 problem (1 broken link)",
        "ignored: 1",
    ]


def test_markdown_inline_image_reference_and_autolink_targets_are_all_ignorable(tmp_path, capsys):
    write_site(
        tmp_path,
        {
            "page.md": (
                "# Title\n\n"
                "[inline](gone.md) and ![img](gone.png)\n\n"
                "[ref][r]\n\n"
                "[r]: gone-ref.md\n\n"
                "<https://example.invalid/x>\n"
            )
        },
    )
    code = main(["check", str(tmp_path), "--ignore", "gone", "--ignore", r"example\.invalid"])
    assert code == 0
    assert stdout_lines(capsys) == ["no problems", "ignored: 4"]


def test_link_to_an_excluded_page_still_resolves_and_its_links_are_not_counted(tmp_path, capsys):
    write_config(tmp_path, 'exclude = ["drafts/*"]\nignore = ["gone"]')
    write_site(
        tmp_path / "site",
        {
            "index.html": '<a href="drafts/a.html">draft</a>',
            "drafts/a.html": '<a href="gone.html">x</a><a href="other.html">y</a>',
        },
    )
    assert main(["check", str(tmp_path / "site")]) == 0
    assert stdout_lines(capsys) == ["no problems"]


def test_exclude_globs_match_names_with_spaces_and_unicode_and_can_exclude_everything(
    tmp_path, capsys
):
    write_config(tmp_path, 'exclude = ["my drafts/*", "*é.md"]')
    site = tmp_path / "site"
    write_site(
        site,
        {
            "index.html": "<p>ok</p>",
            "my drafts/Ünï.html": '<a href="gone.html">x</a>',
            "notes/café.md": "[x](gone.md)\n",
            "notes/keep.md": "# Keep\n",
        },
    )
    assert main(["check", str(site)]) == 0
    assert "2 files scanned" in capsys.readouterr().err

    write_config(tmp_path, 'exclude = ["*"]')
    assert main(["check", str(site)]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines() == ["no problems"]
    assert "0 files scanned" in captured.err


def test_config_is_found_above_a_path_with_spaces_and_unicode_and_reads_unicode_patterns(
    tmp_path, capsys
):
    project = tmp_path / "my docs é"
    write_config(project, "ignore = ['ünï\\.html', 'a b']")
    links = ["ünï.html", "a b.html", "other.html"]
    write_site(
        project / "site dir",
        {"index.html": "".join(f'<a href="{href}">x</a>' for href in links)},
    )
    assert main(["check", str(project / "site dir")]) == 1
    assert stdout_lines(capsys) == [
        "index.html:1  broken link  other.html",
        "1 problem (1 broken link)",
        "ignored: 2",
    ]


def test_thousands_of_links_and_very_long_hrefs_are_handled(tmp_path, capsys):
    ignored_links = "".join(f'<a href="gone/{number}.html">x</a>\n' for number in range(3000))
    long_ignored = "gone/" + "x" * 100_000 + ".html"
    long_broken = "y" * 100_000 + ".html"
    write_site(
        tmp_path,
        {
            "index.html": (
                f'{ignored_links}<a href="{long_ignored}">a</a><a href="{long_broken}">b</a>'
            )
        },
    )
    assert main(["check", str(tmp_path), "--ignore", "^gone/"]) == 1
    lines = stdout_lines(capsys)
    assert lines[0] == f"index.html:3001  broken link  {long_broken}"
    assert lines[1:] == ["1 problem (1 broken link)", "ignored: 3001"]
