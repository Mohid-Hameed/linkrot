import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from linkrot import __version__
from linkrot.external import RetryBudget, external_findings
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
    check.add_argument(
        "--external",
        action="store_true",
        help="after the internal pass, check http(s) links over the network",
    )
    check.add_argument(
        "--timeout", type=float, default=10.0, help="seconds per request (default: 10)"
    )
    check.add_argument(
        "--per-host",
        type=int,
        default=2,
        help="concurrent requests allowed per host (default: 2)",
    )
    check.add_argument("--workers", type=int, default=8, help="thread pool size (default: 8)")
    check.add_argument(
        "--retries",
        type=int,
        default=10,
        help="retries shared by the whole run, for timeouts, connection errors, 429 and 5xx "
        "(default: 10)",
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
    problems = len(resolution.findings)
    if args.external:
        findings, checked = external_findings(
            documents,
            timeout=args.timeout,
            per_host=args.per_host,
            workers=args.workers,
            budget=RetryBudget(args.retries),
        )
        print("\nExternal")
        print(format_text(findings, args.path))
        problems += len(findings)
        external_note = f"{plural(checked, 'external URL')} checked"
    else:
        external_note = f"{plural(resolution.external_links, 'external link')} not checked"
    print(
        f"{plural(len(documents), 'file')} scanned, {external_note}, "
        f"{resolution.ignored_links} ignored",
        file=sys.stderr,
    )
    if problems and not args.exit_zero:
        return 1
    return 0
