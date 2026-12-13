from pathlib import Path

import pytest

from linkrot.md_extract import extract_markdown, github_slug
from linkrot.model import Link

PAGE = Path("page.md")


@pytest.mark.parametrize(
    ("heading", "slug"),
    [
        ("Installation", "installation"),
        ("Getting Started", "getting-started"),
        ("What's new? (v2.0)", "whats-new-v20"),
        ("snake_case and kebab-case", "snake_case-and-kebab-case"),
        ("Two  spaces", "two--spaces"),
        ("C++ & C#", "c--c"),
        ("Café Münchën", "café-münchën"),
        ("Привет мир", "привет-мир"),
        ("日本語 docs", "日本語-docs"),
        ("Release 🚀 notes", "release--notes"),
        ("❤️ Thanks", "-thanks"),
        ("See [the guide](guide.md#top) now", "see-the-guide-now"),
        ("Use `<div>` tags", "use-div-tags"),
        ("Plain <em>html</em> inside", "plain-html-inside"),
        ("  padded  ", "padded"),
        ("", ""),
        ("!!!", ""),
        ("  spaced   out  ", "spaced---out"),
        ("A_b-C", "a_b-c"),
    ],
)
def test_github_slug_table(heading, slug):
    assert github_slug(heading) == slug


def test_duplicate_headings_get_numeric_suffixes():
    text = "# Usage\n## Usage\n### Usage\n"
    assert extract_markdown(PAGE, text).anchors == {"usage", "usage-1", "usage-2"}


def test_duplicate_suffix_skips_a_slug_already_taken():
    text = "# A\n# A 1\n# A\n"
    assert extract_markdown(PAGE, text).anchors == {"a", "a-1", "a-2"}


def test_inline_code_text_stays_in_atx_heading_slug():
    assert extract_markdown(PAGE, "## Use `<div>` tags\n").anchors == {"use-div-tags"}


def test_inline_code_text_stays_in_setext_heading_slug():
    assert extract_markdown(PAGE, "Use `<div>` tags\n---\n").anchors == {"use-div-tags"}


def test_heading_forms():
    text = "# One #\n##Not a heading\n   ### Three\nFour\n====\nFive\n----\n#\n"
    assert extract_markdown(PAGE, text).anchors == {"one", "three", "four", "five", ""}


def test_rule_after_atx_heading_is_not_a_setext_heading():
    assert extract_markdown(PAGE, "# Title\n---\n").anchors == {"title"}


def test_explicit_anchor_tags_count_as_anchors():
    text = (
        '<a id="top"></a>\n<a name=old-name>x</a>\n<a href="x.md" id=\'both\' name="pair">y</a>\n'
    )
    assert extract_markdown(PAGE, text).anchors == {"top", "old-name", "both", "pair"}


def test_inline_links_and_images_with_line_numbers():
    text = (
        "intro\n"
        'See [guide](guide.md#setup) and ![logo](img/logo.png "Logo").\n'
        "[wiki](https://en.wikipedia.org/wiki/Foo_(bar)) and [angle](<my file.md>)\n"
        "[same page](#intro)\n"
    )
    assert extract_markdown(PAGE, text).links == [
        Link("guide.md#setup", 2),
        Link("img/logo.png", 2),
        Link("https://en.wikipedia.org/wiki/Foo_(bar)", 3),
        Link("my file.md", 3),
        Link("#intro", 4),
    ]


def test_empty_inline_target_is_skipped():
    assert extract_markdown(PAGE, "[nothing]() and [blank](  )\n").links == []


def test_reference_definitions_are_reported_once_at_their_line():
    text = (
        "Read [the docs][docs] or [again][docs].\n"
        "\n"
        '[docs]: docs/index.md#start "Title"\n'
        "[Other]: <other file.md>\n"
        "[^1]: a footnote, not a link\n"
    )
    assert extract_markdown(PAGE, text).links == [
        Link("docs/index.md#start", 3),
        Link("other file.md", 4),
    ]


def test_autolinks_are_reported_without_double_counting_angle_inline_links():
    text = "Visit <https://example.com/a> or [x](<https://example.org/b>) <not a link>\n"
    assert extract_markdown(PAGE, text).links == [
        Link("https://example.com/a", 1),
        Link("https://example.org/b", 1),
    ]


def test_fenced_code_is_skipped_for_links_headings_and_anchors():
    text = (
        "```md\n"
        "[a](skipped.md)\n"
        "# Not a heading\n"
        '<a id="nope"></a>\n'
        "```\n"
        "~~~~\n"
        "[b](skipped.md)\n"
        "~~~\n"
        "[c](still-skipped.md)\n"
        "~~~~\n"
        "[d](kept.md)\n"
    )
    document = extract_markdown(PAGE, text)
    assert document.links == [Link("kept.md", 11)]
    assert document.anchors == set()


def test_unclosed_fence_hides_the_rest_of_the_file():
    document = extract_markdown(PAGE, "[a](one.md)\n```\n[b](two.md)\n")
    assert document.links == [Link("one.md", 1)]


def test_shorter_closing_fence_does_not_close():
    text = "````\n```\n[a](skipped.md)\n````\n[b](kept.md)\n"
    assert extract_markdown(PAGE, text).links == [Link("kept.md", 5)]


def test_inline_code_is_skipped_but_surrounding_links_are_not():
    text = (
        "Use `[a](skipped.md)` or ``[b](`x`.md)`` then [c](kept.md) and `<https://skipped.dev>`\n"
    )
    assert extract_markdown(PAGE, text).links == [Link("kept.md", 1)]


def test_document_keeps_its_path():
    assert extract_markdown(PAGE, "").path == PAGE


def test_fence_inside_list_item_and_blockquote_is_skipped():
    text = (
        "- item\n"
        "  ```sh\n"
        "  [a](skipped.md)\n"
        "  ```\n"
        "> ```\n"
        "> [b](skipped.md)\n"
        "> ```\n"
        "1. ~~~\n"
        "   [c](skipped.md)\n"
        "   ~~~\n"
        "[d](kept.md)\n"
    )
    assert extract_markdown(PAGE, text).links == [Link("kept.md", 11)]


@pytest.mark.parametrize("previous", ["- item", "* item", "1. item", "| a | b |", "> quote"])
def test_rule_after_list_table_or_quote_line_is_not_a_setext_heading(previous):
    assert extract_markdown(PAGE, f"{previous}\n---\n").anchors == set()
