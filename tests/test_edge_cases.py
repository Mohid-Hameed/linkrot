from linkrot.report_text import format_text
from linkrot.resolver import BROKEN_ANCHOR, BROKEN_LINK
from tests.helpers import check, write_site


def summarize(root):
    return [(f.path.name, f.line, f.kind, f.target) for f in check(root).findings]


def test_empty_site_has_no_findings(tmp_path):
    resolution = check(tmp_path)
    assert resolution.findings == []
    assert format_text(resolution.findings, tmp_path) == "no problems"


def test_unicode_and_space_filenames_resolve(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": (
                '<a href="caf%C3%A9.html#%C3%BCber">a</a>'
                '<a href="my%20page.html">b</a>'
                '<a href="my page.html">c</a>'
                '<a href="café.html">d</a>'
            ),
            "café.html": '<h1 id="über">x</h1>',
            "my page.html": "",
        },
    )
    assert summarize(tmp_path) == []


def test_anchor_match_is_case_sensitive(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="#Install">x</a><h2 id="install">i</h2>'})
    assert summarize(tmp_path) == [("index.html", 1, BROKEN_ANCHOR, "#Install")]


def test_multiline_tag_reports_its_start_line_and_long_lines_are_scanned(tmp_path):
    long_line = "".join(f'<a href="gone{n}.html">x</a>' for n in range(2000))
    write_site(
        tmp_path,
        {"index.html": '\n\n<a\n  class="x"\n  href="gone.html">x</a>\n' + long_line},
    )
    found = summarize(tmp_path)
    assert found[0] == ("index.html", 3, BROKEN_LINK, "gone.html")
    assert len(found) == 2001
    assert {line for _, line, _, _ in found[1:]} == {6}


def test_dot_segments_and_query_on_directory_links(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": '<h1 id="top-section">x</h1>',
            "docs/index.html": (
                '<a href=".">a</a><a href="./">b</a><a href="../?v=1#top-section">c</a>'
                '<a href="../#nope">d</a><a href="?v=2">e</a>'
            ),
        },
    )
    assert summarize(tmp_path) == [("index.html", 1, BROKEN_ANCHOR, "../#nope")]


def test_uppercase_extension_and_markup_are_scanned(tmp_path):
    write_site(
        tmp_path,
        {
            "PAGE.HTML": '<A HREF="missing.html">x</A><P ID="Sec">',
            "b.html": '<a href="PAGE.HTML#Sec">y</a>',
        },
    )
    assert summarize(tmp_path) == [("PAGE.HTML", 1, BROKEN_LINK, "missing.html")]


def test_findings_are_ordered_by_path_then_line(tmp_path):
    write_site(
        tmp_path,
        {
            "z.html": '<a href="a1.html">x</a>',
            "a.html": '<a href="b1.html">x</a>\n<a href="b2.html">x</a>',
            "m/n.html": '<a href="c1.html">x</a>',
        },
    )
    order = [(f.path.relative_to(tmp_path).as_posix(), f.line) for f in check(tmp_path).findings]
    assert order == [("a.html", 1), ("a.html", 2), ("m/n.html", 1), ("z.html", 1)]


def test_scheme_case_and_blank_targets(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": (
                '<a href="MAILTO:a@b.c">a</a><a href="HTTPS://Example.com/x">b</a>'
                '<a href="JavaScript:void(0)">c</a><a href="//cdn.example.com/x">d</a>'
                '<a href="  ">e</a><a href="">f</a>'
            )
        },
    )
    resolution = check(tmp_path)
    assert resolution.findings == []
    assert resolution.external_links == 2
    assert resolution.ignored_links == 2
