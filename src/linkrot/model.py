from dataclasses import dataclass, field
from pathlib import Path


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
