from pathlib import Path

import pytest

from linkrot.md_extract import extract_markdown, github_slug
from linkrot.resolver import MISSING_HEADING
from tests.helpers import check, write_site


def extract(text):
    return extract_markdown(Path("a.md"), text)


def test_form_feed_and_unicode_line_separators_do_not_shift_line_numbers():
    document = extract("one\x0c\ntwo still two\n[x](gone.md)\n")
    assert [link.line for link in document.links] == [3]


def test_crlf_line_endings_report_same_lines():
    document = extract("# Title\r\n\r\n[a](a.md)\r\n[b](b.md)")
    assert [(link.target, link.line) for link in document.links] == [("a.md", 3), ("b.md", 4)]


@pytest.mark.parametrize("text", ["", "\n", "   \n\t\n"])
def test_empty_and_whitespace_only_files_have_nothing(text):
    document = extract(text)
    assert document.links == []
    assert document.anchors == set()


def test_many_duplicate_headings_number_sequentially():
    document = extract("\n".join("## Same" for _ in range(30)))
    assert document.anchors == {"same"} | {f"same-{n}" for n in range(1, 30)}


def test_very_long_line_with_many_links_is_fully_scanned():
    text = "".join(f"[x](gone{n}.md)" for n in range(5000))
    assert len(extract(text).links) == 5000


def test_missing_heading_reported_for_unicode_heading_typo(tmp_path):
    write_site(
        tmp_path,
        {
            "index.md": "[ok](über.md#größe-1) [bad](über.md#grosse)\n",
            "über.md": "# Größe\n\n# Größe\n",
        },
    )
    findings = [(f.line, f.kind, f.target) for f in check(tmp_path).findings]
    assert findings == [(1, MISSING_HEADING, "über.md#grosse")]


def test_percent_encoded_fragment_matches_unicode_heading(tmp_path):
    write_site(tmp_path, {"index.md": "[ok](#caf%C3%A9-menu)\n\n## Café Menu\n"})
    assert check(tmp_path).findings == []


@pytest.mark.parametrize(
    ("heading", "slug"),
    [("", ""), ("!!!", ""), ("  spaced   out  ", "spaced---out"), ("A_b-C", "a_b-c")],
)
def test_slug_boundaries(heading, slug):
    assert github_slug(heading) == slug
