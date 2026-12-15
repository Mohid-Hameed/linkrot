import os
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path

from linkrot.html_extract import extract_html
from linkrot.md_extract import extract_markdown
from linkrot.model import Document

HTML_SUFFIXES = {".html", ".htm"}
MARKDOWN_SUFFIXES = {".md"}


def _raise(error: OSError) -> None:
    raise error


def scan_documents(root: Path, exclude: Iterable[str] = ()) -> list[Document]:
    """Parse every HTML and Markdown file under root, in sorted path order.

    `exclude` globs are matched against each path relative to root, with `/` separators;
    `*` also crosses directories, so `drafts/*` skips a whole tree.

    Raises OSError naming the path when a directory or page cannot be read.
    """
    # os.walk reports unreadable directories only through onerror; without it
    # their pages would be skipped and the site reported as clean.
    paths = sorted(
        Path(directory, name)
        for directory, _, names in os.walk(root, onerror=_raise)
        for name in names
        if Path(name).suffix.lower() in HTML_SUFFIXES | MARKDOWN_SUFFIXES
    )
    exclude = tuple(exclude)
    paths = [
        path
        for path in paths
        if not any(fnmatchcase(path.relative_to(root).as_posix(), glob) for glob in exclude)
    ]
    # Built sites contain files in legacy encodings; replacing bad bytes keeps
    # the ASCII markup parseable instead of aborting the whole scan.
    documents = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        extract = extract_markdown if path.suffix.lower() in MARKDOWN_SUFFIXES else extract_html
        documents.append(extract(path, text))
    return documents
