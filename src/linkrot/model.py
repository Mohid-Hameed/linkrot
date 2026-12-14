from dataclasses import dataclass, field
from pathlib import Path

EXTERNAL_KIND = "external"


@dataclass(frozen=True)
class Link:
    target: str
    line: int


@dataclass
class Document:
    path: Path
    links: list[Link] = field(default_factory=list)
    anchors: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    kind: str
    target: str
    # Why the link is broken: the HTTP status or error text for external links.
    detail: str = ""

    @property
    def label(self) -> str:
        """The kind as the text report prints it; external findings include their reason."""
        return f"{self.kind} {self.detail}" if self.kind == EXTERNAL_KIND else self.kind


@dataclass(frozen=True)
class UrlCheck:
    """Outcome of one URL check: an HTTP status, or an error when no response arrived."""

    status: int | None = None
    error: str | None = None
    # True only for failures that may succeed on another attempt (timeouts, connection errors).
    transient: bool = False

    @property
    def ok(self) -> bool:
        # A 3xx that reaches the caller is a redirect urllib could not follow (no Location).
        return self.error is None and self.status is not None and self.status < 300
