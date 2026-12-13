import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from linkrot import __version__

SCANNED_SUFFIXES = {".html", ".htm", ".md"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="linkrot",
        description="Check a built site or Markdown folder for broken links and anchors.",
    )
    parser.add_argument("--version", action="version", version=f"linkrot {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)
    check = subcommands.add_parser("check", help="scan a directory for links")
    check.add_argument("path", type=Path, help="built site or Markdown directory")
    return parser


def count_documents(root: Path) -> int:
    return sum(1 for path in root.rglob("*") if path.is_file() and path.suffix in SCANNED_SUFFIXES)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.path.is_dir():
        print(f"linkrot: not a directory: {args.path}", file=sys.stderr)
        return 2
    print(f"scanned {count_documents(args.path)} files")
    return 0
