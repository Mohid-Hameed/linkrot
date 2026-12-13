from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from linkrot.model import Document, Finding

BROKEN_LINK = "broken link"
BROKEN_ANCHOR = "broken anchor"

EXTERNAL_SCHEMES = {"http", "https"}
# HTML says "#" and "#top" always scroll to the top, even with no matching id.
IMPLICIT_ANCHORS = {"", "top"}


@dataclass
class Resolution:
    findings: list[Finding] = field(default_factory=list)
    external_links: int = 0
    ignored_links: int = 0


def classify(target: str) -> str:
    """Return "external", "ignored", "anchor" or "file" for a link target."""
    parts = urlsplit(target)
    if parts.scheme.lower() in EXTERNAL_SCHEMES or (parts.netloc and not parts.scheme):
        return "external"
    if parts.scheme:
        return "ignored"
    if not parts.path and not parts.netloc:
        return "anchor"
    return "file"


def _target_file(root: Path, source: Path, url_path: str) -> Path | None:
    """Map a link path to an existing file, or None when it is missing."""
    unquoted = unquote(url_path)
    base = root if unquoted.startswith("/") else source.parent
    candidate = (base / unquoted.lstrip("/")).resolve()
    if not candidate.is_relative_to(root):
        return None
    if candidate.is_dir():
        candidate = candidate / "index.html"
    elif unquoted.endswith("/"):
        return None
    return candidate if candidate.is_file() else None


def resolve_internal(root: Path, documents: list[Document]) -> Resolution:
    """Check file and anchor links between documents without touching the network."""
    resolved_root = root.resolve()
    by_path = {document.path.resolve(): document for document in documents}
    resolution = Resolution()

    for document in documents:
        for link in document.links:
            kind = classify(link.target)
            if kind == "external":
                resolution.external_links += 1
                continue
            if kind == "ignored":
                resolution.ignored_links += 1
                continue

            parts = urlsplit(link.target)
            if kind == "anchor":
                target_document: Document | None = document
            else:
                target_file = _target_file(resolved_root, document.path, parts.path)
                if target_file is None:
                    resolution.findings.append(
                        Finding(document.path, link.line, BROKEN_LINK, link.target)
                    )
                    continue
                # Only scanned HTML has a known anchor set; other files are not checked.
                target_document = by_path.get(target_file)

            fragment = unquote(parts.fragment)
            if target_document is None or fragment in IMPLICIT_ANCHORS:
                continue
            if fragment not in target_document.anchors:
                resolution.findings.append(
                    Finding(document.path, link.line, BROKEN_ANCHOR, link.target)
                )
    return resolution
