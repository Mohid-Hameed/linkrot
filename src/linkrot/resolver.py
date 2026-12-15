import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from urllib.parse import unquote, urlsplit

from linkrot.model import Document, Finding
from linkrot.scanner import MARKDOWN_SUFFIXES

BROKEN_LINK = "broken link"
BROKEN_ANCHOR = "broken anchor"
MISSING_HEADING = "missing heading"

_DETAIL = {
    BROKEN_LINK: "target file not found",
    BROKEN_ANCHOR: "target page has no element with this id or name",
    MISSING_HEADING: "target document has no heading with this slug",
}

EXTERNAL_SCHEMES = {"http", "https"}
# HTML says "#" and "#top" always scroll to the top, even with no matching id.
IMPLICIT_ANCHORS = {"", "top"}


class LinkKind(Enum):
    FILE = "file"
    ANCHOR = "anchor"
    EXTERNAL = "external"
    IGNORED = "ignored"


@dataclass
class Resolution:
    findings: list[Finding] = field(default_factory=list)
    external_links: int = 0
    ignored_links: int = 0
    # Links skipped because a user ignore pattern matched; ignored_links counts only scheme skips.
    ignored_by_pattern: int = 0


def compile_ignore(patterns: Iterable[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern) for pattern in patterns)


def is_ignored(target: str, patterns: Iterable[re.Pattern[str]]) -> bool:
    """True when a pattern matches anywhere in the raw href, so `missing\\.html` needs no `.*`."""
    return any(pattern.search(target) for pattern in patterns)


def classify(target: str) -> LinkKind:
    try:
        parts = urlsplit(target)
    except ValueError:
        # urlsplit rejects hosts such as "[::1" outright; the link is still external and
        # the external pass reports it as unreachable.
        scheme = target.lstrip().split(":", 1)[0].lower()
        is_external = scheme in EXTERNAL_SCHEMES or target.lstrip().startswith("//")
        return LinkKind.EXTERNAL if is_external else LinkKind.IGNORED
    if parts.scheme.lower() in EXTERNAL_SCHEMES or (parts.netloc and not parts.scheme):
        return LinkKind.EXTERNAL
    if parts.scheme:
        return LinkKind.IGNORED
    if not parts.path and not parts.netloc:
        return LinkKind.ANCHOR
    return LinkKind.FILE


def _target_file(root: Path, source: Path, url_path: str) -> Path | None:
    """Map a link path to an existing file, or None when it is missing."""
    unquoted = unquote(url_path)
    base = root if unquoted.startswith("/") else source.parent
    # Overlong names raise OSError and NUL bytes raise ValueError; such a target cannot exist.
    try:
        candidate = (base / unquoted.lstrip("/")).resolve()
        if not candidate.is_relative_to(root):
            return None
        if candidate.is_dir():
            candidate = candidate / "index.html"
        elif unquoted.endswith("/"):
            return None
        return candidate if candidate.is_file() else None
    except (OSError, ValueError):
        return None


def resolve_internal(
    root: Path, documents: list[Document], ignore: Iterable[re.Pattern[str]] = ()
) -> Resolution:
    """Check file and anchor links between documents without touching the network."""
    resolved_root = root.resolve()
    by_path = {document.path.resolve(): document for document in documents}
    ignore = tuple(ignore)
    resolution = Resolution()
    # Shared nav and footer links repeat on every page; look each path up once per directory.
    target_files: dict[tuple[Path, str], Path | None] = {}

    for document in documents:
        for link in document.links:
            if is_ignored(link.target, ignore):
                resolution.ignored_by_pattern += 1
                continue
            kind = classify(link.target)
            if kind is LinkKind.EXTERNAL:
                resolution.external_links += 1
                continue
            if kind is LinkKind.IGNORED:
                resolution.ignored_links += 1
                continue

            parts = urlsplit(link.target)
            if kind is LinkKind.ANCHOR:
                target_document: Document | None = document
            else:
                lookup = (document.path.parent, parts.path)
                if lookup not in target_files:
                    target_files[lookup] = _target_file(resolved_root, document.path, parts.path)
                target_file = target_files[lookup]
                if target_file is None:
                    resolution.findings.append(
                        Finding(
                            document.path, link.line, BROKEN_LINK, link.target, _DETAIL[BROKEN_LINK]
                        )
                    )
                    continue
                # Only scanned documents have a known anchor set; other files are not checked.
                target_document = by_path.get(target_file)

            fragment = unquote(parts.fragment)
            if target_document is None or fragment in IMPLICIT_ANCHORS:
                continue
            if fragment not in target_document.anchors:
                finding_kind = (
                    MISSING_HEADING
                    if target_document.path.suffix.lower() in MARKDOWN_SUFFIXES
                    else BROKEN_ANCHOR
                )
                resolution.findings.append(
                    Finding(
                        document.path, link.line, finding_kind, link.target, _DETAIL[finding_kind]
                    )
                )
    return resolution
