from pathlib import Path

from linkrot.html_extract import extract_html
from linkrot.model import Link

PAGE = Path("page.html")


def test_anchor_href_with_line_number():
    document = extract_html(PAGE, "<html>\n<body>\n<a href='guide.html#x'>go</a>\n</body></html>")
    assert document.links == [Link("guide.html#x", 3)]


def test_img_and_link_tags_are_collected():
    text = (
        '<link rel="stylesheet" href="style.css">\n'
        '<img src="logo.png" alt="">\n'
        '<a href="b.html">b</a>'
    )
    document = extract_html(PAGE, text)
    assert document.links == [Link("style.css", 1), Link("logo.png", 2), Link("b.html", 3)]


def test_id_attribute_defines_anchor_on_any_element():
    document = extract_html(PAGE, '<h2 id="install">Install</h2><div id="faq"></div>')
    assert document.anchors == {"install", "faq"}


def test_name_attribute_defines_anchor_on_a_only():
    document = extract_html(PAGE, '<a name="old-anchor"></a><input name="email">')
    assert document.anchors == {"old-anchor"}


def test_duplicate_ids_collapse_to_one_anchor():
    document = extract_html(PAGE, '<p id="dup"></p><p id="dup"></p>')
    assert document.anchors == {"dup"}


def test_anchor_without_href_and_empty_href_are_skipped():
    document = extract_html(PAGE, '<a name="top">top</a><a href="">empty</a><a href="  ">blank</a>')
    assert document.links == []


def test_document_keeps_its_path():
    assert extract_html(PAGE, "").path == PAGE
