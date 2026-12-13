from linkrot.resolver import BROKEN_ANCHOR, BROKEN_LINK, MISSING_HEADING, LinkKind, classify
from linkrot.scanner import scan_documents
from tests.helpers import check, write_site


def test_classify_sorts_targets_into_kinds():
    assert classify("https://example.com/x") == LinkKind.EXTERNAL
    assert classify("//cdn.example.com/x.js") == LinkKind.EXTERNAL
    assert classify("mailto:a@example.com") == LinkKind.IGNORED
    assert classify("tel:+123") == LinkKind.IGNORED
    assert classify("javascript:void(0)") == LinkKind.IGNORED
    assert classify("data:image/png;base64,AAAA") == LinkKind.IGNORED
    assert classify("#intro") == LinkKind.ANCHOR
    assert classify("page.html#intro") == LinkKind.FILE


def test_scan_reads_html_htm_and_md_only(tmp_path):
    write_site(tmp_path, {"a.html": "", "b.htm": "", "c.md": "", "e.txt": "", "sub/d.html": ""})
    names = [document.path.name for document in scan_documents(tmp_path)]
    assert names == ["a.html", "b.htm", "c.md", "d.html"]


def test_missing_heading_in_markdown_target(tmp_path):
    write_site(
        tmp_path,
        {
            "README.md": "[go](setup.md#instalation) [ok](setup.md#installation) [me](#nope)\n",
            "setup.md": "## Installation\n",
            "page.html": '<a href="setup.md#instalation">x</a>',
        },
    )
    findings = check(tmp_path).findings
    assert [(f.path.name, f.kind, f.target) for f in findings] == [
        ("README.md", MISSING_HEADING, "setup.md#instalation"),
        ("README.md", MISSING_HEADING, "#nope"),
        ("page.html", MISSING_HEADING, "setup.md#instalation"),
    ]


def test_missing_file_is_a_broken_link(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="missing.html">x</a>'})
    findings = check(tmp_path).findings
    assert [(f.kind, f.target, f.line) for f in findings] == [(BROKEN_LINK, "missing.html", 1)]
    assert findings[0].path == tmp_path / "index.html"


def test_existing_file_and_anchor_pass(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": '<a href="guide.html#install">x</a>',
            "guide.html": '<h2 id="install">Install</h2>',
        },
    )
    assert check(tmp_path).findings == []


def test_missing_anchor_in_other_page(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": '<a href="guide.html#instal">x</a>',
            "guide.html": '<h2 id="install">Install</h2>',
        },
    )
    findings = check(tmp_path).findings
    assert [(f.kind, f.target) for f in findings] == [(BROKEN_ANCHOR, "guide.html#instal")]


def test_same_page_anchor(tmp_path):
    write_site(
        tmp_path,
        {"index.html": '<a href="#here">ok</a>\n<a href="#gone">bad</a><a name="here"></a>'},
    )
    findings = check(tmp_path).findings
    assert [(f.kind, f.target, f.line) for f in findings] == [(BROKEN_ANCHOR, "#gone", 2)]


def test_top_and_empty_fragments_are_always_valid(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="#">a</a><a href="#top">b</a>'})
    assert check(tmp_path).findings == []


def test_directory_link_maps_to_index_html(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": (
                '<a href="docs/">a</a><a href="docs/#api">b</a><a href="docs/#nope">c</a>'
            ),
            "docs/index.html": '<h1 id="api">API</h1>',
        },
    )
    findings = check(tmp_path).findings
    assert [(f.kind, f.target) for f in findings] == [(BROKEN_ANCHOR, "docs/#nope")]


def test_directory_without_index_is_broken(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="empty/">a</a>', "empty/readme.txt": "x"})
    assert [f.kind for f in check(tmp_path).findings] == [BROKEN_LINK]


def test_trailing_slash_on_a_file_is_broken(tmp_path):
    write_site(tmp_path, {"index.html": '<a href="page.html/">a</a>', "page.html": ""})
    assert [f.kind for f in check(tmp_path).findings] == [BROKEN_LINK]


def test_root_relative_links_resolve_against_scanned_root(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": "",
            "docs/deep/page.html": '<a href="/index.html">ok</a><a href="/nope.html">bad</a>',
        },
    )
    findings = check(tmp_path).findings
    assert [(f.kind, f.target) for f in findings] == [(BROKEN_LINK, "/nope.html")]


def test_relative_parent_links(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": "",
            "docs/page.html": '<a href="../index.html">ok</a><a href="../x.html">bad</a>',
        },
    )
    assert [f.target for f in check(tmp_path).findings] == ["../x.html"]


def test_links_escaping_the_root_are_broken(tmp_path):
    root = tmp_path / "site"
    write_site(root, {"index.html": '<a href="../outside.html">x</a>'})
    (tmp_path / "outside.html").write_text("", encoding="utf-8")
    assert [f.kind for f in check(root).findings] == [BROKEN_LINK]


def test_query_string_is_ignored_for_file_lookup(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": '<a href="guide.html?v=2#install">x</a>',
            "guide.html": '<p id="install"></p>',
        },
    )
    assert check(tmp_path).findings == []


def test_percent_encoded_paths_and_fragments(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": '<a href="my%20page.html#a%20b">x</a>',
            "my page.html": '<p id="a b"></p>',
        },
    )
    assert check(tmp_path).findings == []


def test_non_html_targets_are_checked_for_existence_only(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": '<link href="style.css"><img src="logo.png#x"><img src="gone.png">',
            "style.css": "",
            "logo.png": "",
        },
    )
    assert [f.target for f in check(tmp_path).findings] == ["gone.png"]


def test_external_and_ignored_links_are_counted_not_checked(tmp_path):
    write_site(
        tmp_path,
        {
            "index.html": (
                '<a href="https://example.com/a">a</a><a href="http://example.org">b</a>'
                '<a href="mailto:x@example.com">c</a><a href="tel:1">d</a>'
                '<a href="javascript:void(0)">e</a><img src="data:image/gif;base64,AAAA">'
            )
        },
    )
    resolution = check(tmp_path)
    assert resolution.findings == []
    assert resolution.external_links == 2
    assert resolution.ignored_links == 4


def test_overlong_and_nul_targets_are_broken_links_not_crashes(tmp_path):
    long_name = "a" * 5000
    write_site(
        tmp_path, {"index.html": f'<a href="{long_name}.html">x</a><a href="a%00b.html">y</a>'}
    )
    findings = check(tmp_path).findings
    assert [f.kind for f in findings] == [BROKEN_LINK, BROKEN_LINK]
