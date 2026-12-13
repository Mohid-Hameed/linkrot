from pathlib import Path

from linkrot.html_extract import extract_html
from linkrot.model import Document

HTML_SUFFIXES = {".html", ".htm"}


def scan_html(root: Path) -> list[Document]:
    """Parse every HTML file under root, in sorted path order."""
    paths = sorted(
        path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in HTML_SUFFIXES
    )
    # Built sites contain files in legacy encodings; replacing bad bytes keeps
    # the ASCII markup parseable instead of aborting the whole scan.
    return [
        extract_html(path, path.read_text(encoding="utf-8", errors="replace")) for path in paths
    ]
