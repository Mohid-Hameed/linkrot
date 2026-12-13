import os
from pathlib import Path

from linkrot.html_extract import extract_html
from linkrot.model import Document

HTML_SUFFIXES = {".html", ".htm"}


def _raise(error: OSError) -> None:
    raise error


def scan_html(root: Path) -> list[Document]:
    """Parse every HTML file under root, in sorted path order.

    Raises OSError naming the path when a directory or page cannot be read.
    """
    # os.walk reports unreadable directories only through onerror; without it
    # their pages would be skipped and the site reported as clean.
    paths = sorted(
        Path(directory, name)
        for directory, _, names in os.walk(root, onerror=_raise)
        for name in names
        if Path(name).suffix.lower() in HTML_SUFFIXES
    )
    # Built sites contain files in legacy encodings; replacing bad bytes keeps
    # the ASCII markup parseable instead of aborting the whole scan.
    return [
        extract_html(path, path.read_text(encoding="utf-8", errors="replace")) for path in paths
    ]
