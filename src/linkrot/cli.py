import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from linkrot import __version__
from linkrot.report_text import format_text, plural
from linkrot.resolver import resolve_internal
from linkrot.scanner import scan_documents


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="linkrot",
        description="Check a built site or Markdown folder for broken links and anchors.",
    )
    parser.add_argument("--version", action="version", version=f"linkrot {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)
    check = subcommands.add_parser("check", help="scan a directory for links")
    check.add_argument("path", type=Path, help="built site directory")
    check.add_argument(
        "--exit-zero",
        action="store_true",
        help="exit with status 0 even when problems are found",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.path.is_dir():
        print(f"linkrot: not a directory: {args.path}", file=sys.stderr)
        return 2
    try:
        documents = scan_documents(args.path)
    except OSError as error:
        print(f"linkrot: cannot read {error.filename}: {error.strerror}", file=sys.stderr)
        return 2
    resolution = resolve_internal(args.path, documents)
    print(format_text(resolution.findings, args.path))
    print(
        f"{plural(len(documents), 'file')} scanned, "
        f"{plural(resolution.external_links, 'external link')} not checked, "
        f"{resolution.ignored_links} ignored",
        file=sys.stderr,
    )
    if resolution.findings and not args.exit_zero:
        return 1
    return 0
