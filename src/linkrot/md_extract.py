import re
import unicodedata
from pathlib import Path

from linkrot.model import Document, Link

# Matches `](url)` of inline links and images. One level of balanced parentheses
# is allowed in a bare URL, as in https://en.wikipedia.org/wiki/Foo_(bar).
_INLINE_LINK = re.compile(r"\]\(\s*(?:<([^<>]*)>|((?:[^\s()]|\([^\s()]*\))+))")
_REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[(?!\^)[^\]]+\]:[ \t]*(?:<([^<>]*)>|(\S+))")
# The lookbehind keeps `[t](<http://x>)` from being reported twice.
_AUTOLINK = re.compile(r"(?<!\()<(https?://[^\s<>]+)>")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
# Fences nested in blockquotes and list items are common in READMEs, so any
# run of indentation, `>` and one list marker may precede the fence.
_FENCE_OPEN = re.compile(r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(`{3,}|~{3,})(.*)$")
# Lines that start a container block; a following `---` is a rule, not a setext underline.
_NOT_PARAGRAPH_START = re.compile(r"^(?:[-*+](?:[ \t]|$)|\d+[.)](?:[ \t]|$)|[|>])")
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
_ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_ANCHOR_TAG = re.compile(r"<a\b[^>]*>", re.IGNORECASE)
_ANCHOR_ATTRIBUTE = re.compile(
    r"\s(?:id|name)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>\"']+))", re.IGNORECASE
)
_HEADING_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
# Code spans come first in the alternation so `<div>` keeps its text, as on GitHub.
_CODE_OR_HTML_TAG = re.compile(r"(`+)(.+?)\1|</?[A-Za-z][^>]*>")

# Variation selectors are combining marks, but GitHub drops them with the emoji.
_VARIATION_SELECTORS = range(0xFE00, 0xFE10)


def github_slug(heading: str) -> str:
    """Anchor GitHub generates for a heading, before duplicate suffixes."""
    text = _HEADING_LINK.sub(r"\1", heading)
    text = _CODE_OR_HTML_TAG.sub(lambda match: match.group(2) or "", text).strip().lower()
    kept = []
    for character in text:
        category = unicodedata.category(character)
        is_mark = category in ("Mn", "Mc") and ord(character) not in _VARIATION_SELECTORS
        if category[0] in "LN" or is_mark or character in "-_ ":
            kept.append(character)
    return "".join(kept).replace(" ", "-")


def _unique_slug(slug: str, taken: set[str], counts: dict[str, int]) -> str:
    candidate = slug
    while candidate in taken:
        counts[slug] = counts.get(slug, 0) + 1
        candidate = f"{slug}-{counts[slug]}"
    return candidate


def _closes_fence(line: str, opener: str) -> bool:
    stripped = line.lstrip(" \t>").rstrip()
    return len(stripped) >= len(opener) and set(stripped) == {opener[0]}


def _mask_code_spans(line: str) -> str:
    return _CODE_SPAN.sub(lambda span: " " * len(span.group()), line)


def extract_markdown(path: Path, text: str) -> Document:
    document = Document(path=path)
    heading_counts: dict[str, int] = {}
    fence_opener: str | None = None
    previous_line = ""

    # str.splitlines() also splits on \x0c, U+2028 and others, which editors
    # do not count as line breaks, so reported line numbers would drift.
    for line_number, raw_line in enumerate(_LINE_BREAK.split(text), start=1):
        if fence_opener is not None:
            if _closes_fence(raw_line, fence_opener):
                fence_opener = None
            previous_line = ""
            continue

        fence = _FENCE_OPEN.match(raw_line)
        if fence and not (fence.group(1)[0] == "`" and "`" in fence.group(2)):
            fence_opener = fence.group(1)
            previous_line = ""
            continue

        line = _mask_code_spans(raw_line)

        # Headings use the raw line: GitHub keeps the text inside code spans in the slug.
        heading_text = _heading_text(raw_line, previous_line)
        if heading_text is not None:
            slug = _unique_slug(github_slug(heading_text), document.anchors, heading_counts)
            document.anchors.add(slug)

        for tag in _ANCHOR_TAG.findall(line):
            for attribute in _ANCHOR_ATTRIBUTE.finditer(tag):
                name = next(group for group in attribute.groups() if group is not None)
                if name:
                    document.anchors.add(name)

        definition = _REFERENCE_DEFINITION.match(line)
        if definition:
            _add_link(document, definition.group(1) or definition.group(2), line_number)
        else:
            matches = [
                (match.start(), match.group(1) or match.group(2))
                for match in _INLINE_LINK.finditer(line)
            ]
            matches += [(match.start(), match.group(1)) for match in _AUTOLINK.finditer(line)]
            for _, target in sorted(matches):
                _add_link(document, target, line_number)

        # A line that already was or closed a heading cannot be setext heading text.
        previous_line = "" if heading_text is not None else raw_line

    return document


def _heading_text(line: str, previous_line: str) -> str | None:
    atx = _ATX_HEADING.match(line)
    if atx:
        return atx.group(1) or ""
    paragraph = previous_line.strip()
    if paragraph and not _NOT_PARAGRAPH_START.match(paragraph) and _SETEXT_UNDERLINE.match(line):
        return paragraph
    return None


def _add_link(document: Document, target: str | None, line: int) -> None:
    if target and target.strip():
        document.links.append(Link(target.strip(), line))
