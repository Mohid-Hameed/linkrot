from pathlib import Path

from linkrot.resolver import Resolution, resolve_internal
from linkrot.scanner import scan_documents


def write_site(root: Path, pages: dict[str, str]) -> None:
    for name, text in pages.items():
        page = root / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding="utf-8")


def check(root: Path) -> Resolution:
    return resolve_internal(root, scan_documents(root))
