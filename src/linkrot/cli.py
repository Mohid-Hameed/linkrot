import argparse
import math
import re
import sqlite3
import sys
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path

from linkrot import __version__
from linkrot.cache import DEFAULT_TTL_SECONDS, UrlCache
from linkrot.external import RetryBudget, external_findings
from linkrot.model import Document, Finding
from linkrot.report_html import format_html
from linkrot.report_json import format_json
from linkrot.report_text import format_text, plural
from linkrot.resolver import resolve_internal
from linkrot.scanner import scan_documents

DEFAULT_CACHE_PATH = ".linkrot-cache.sqlite"


def _positive_seconds(text: str) -> float:
    seconds = float(text)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError(f"timeout must be a positive number of seconds: {text}")
    return seconds


_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION = re.compile(r"(\d+(?:\.\d+)?)([smhd]?)")


def _duration_seconds(text: str) -> float:
    """Parse `90`, `30m`, `24h` or `7d` (a bare number is seconds)."""
    match = _DURATION.fullmatch(text.strip().lower())
    if match is None:
        raise argparse.ArgumentTypeError(
            f"cache-ttl must be a duration like 90s, 30m, 24h or 7d: {text}"
        )
    return float(match.group(1)) * _DURATION_UNITS[match.group(2) or "s"]


def _count_at_least(minimum: int, name: str) -> Callable[[str], int]:
    def parse(text: str) -> int:
        count = int(text)
        if count < minimum:
            raise argparse.ArgumentTypeError(f"{name} must be at least {minimum}: {text}")
        return count

    return parse


def _add_network_options(check: argparse.ArgumentParser) -> None:
    check.add_argument(
        "--external",
        action="store_true",
        help="after the internal pass, check http(s) links over the network",
    )
    check.add_argument(
        "--timeout", type=_positive_seconds, default=10.0, help="seconds per request (default: 10)"
    )
    check.add_argument(
        "--per-host",
        type=_count_at_least(1, "per-host"),
        default=2,
        help="concurrent requests allowed per host (default: 2)",
    )
    check.add_argument(
        "--workers",
        type=_count_at_least(1, "workers"),
        default=8,
        help="thread pool size (default: 8)",
    )
    check.add_argument(
        "--retries",
        type=_count_at_least(0, "retries"),
        default=10,
        help="retries shared by the whole run, for timeouts, connection errors, 429 and 5xx "
        "(default: 10)",
    )


def _add_cache_options(check: argparse.ArgumentParser) -> None:
    check.add_argument(
        "--cache-ttl",
        type=_duration_seconds,
        default=DEFAULT_TTL_SECONDS,
        metavar="DURATION",
        help="how long a successful external result is reused, e.g. 90s, 30m, 24h, 7d "
        "(default: 24h)",
    )
    cache_choice = check.add_mutually_exclusive_group()
    cache_choice.add_argument(
        "--cache",
        type=Path,
        default=Path(DEFAULT_CACHE_PATH),
        metavar="PATH",
        help=f"SQLite file for external results (default: {DEFAULT_CACHE_PATH})",
    )
    cache_choice.add_argument(
        "--no-cache", action="store_true", help="neither read nor write the cache"
    )


def _add_report_options(check: argparse.ArgumentParser) -> None:
    check.add_argument(
        "--exit-zero",
        action="store_true",
        help="exit with status 0 even when problems are found",
    )
    check.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="report format on stdout (default: text)",
    )
    check.add_argument(
        "--html",
        type=Path,
        metavar="PATH",
        help="also write a single-file HTML report to PATH",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="linkrot",
        description="Check a built site or Markdown folder for broken links and anchors.",
    )
    parser.add_argument("--version", action="version", version=f"linkrot {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)
    check = subcommands.add_parser("check", help="scan a directory for links")
    check.add_argument("path", type=Path, help="built site directory")
    _add_report_options(check)
    _add_network_options(check)
    _add_cache_options(check)
    return parser


def emit_reports(
    args: argparse.Namespace, documents: list[Document], findings: list[Finding]
) -> int:
    """Print the JSON report and write the HTML file; returns 2 when the file cannot be written."""
    if args.format == "json":
        print(format_json(len(documents), findings, args.path))
    if args.html is None:
        return 0
    try:
        args.html.write_text(format_html(len(documents), findings, args.path), encoding="utf-8")
    except OSError as error:
        print(f"linkrot: cannot write {args.html}: {error.strerror}", file=sys.stderr)
        return 2
    # stdout carries the JSON document when --format json is used.
    announcement_stream = sys.stderr if args.format == "json" else sys.stdout
    print(f"report written: {args.html}", file=announcement_stream)
    return 0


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
    use_cache = args.external and not args.no_cache
    try:
        cache_context = UrlCache(args.cache, args.cache_ttl) if use_cache else nullcontext()
    except sqlite3.Error as error:
        print(f"linkrot: cannot open cache {args.cache}: {error}", file=sys.stderr)
        return 2
    as_text = args.format == "text"
    with cache_context as cache:
        resolution = resolve_internal(args.path, documents)
        if as_text:
            print(format_text(resolution.findings, args.path))
        findings = list(resolution.findings)
        if args.external:
            try:
                report = external_findings(
                    documents,
                    timeout=args.timeout,
                    per_host=args.per_host,
                    workers=args.workers,
                    budget=RetryBudget(args.retries),
                    cache=cache,
                )
            except sqlite3.Error as error:
                print(f"linkrot: cache error in {args.cache}: {error}", file=sys.stderr)
                return 2
            if as_text:
                print("\nExternal")
                print(format_text(report.findings, args.path))
            findings.extend(report.findings)
            external_note = (
                f"{plural(report.checked + report.cached, 'external URL')} "
                f"(cached: {report.cached}, checked: {report.checked})"
            )
        else:
            external_note = f"{plural(resolution.external_links, 'external link')} not checked"
    status = emit_reports(args, documents, findings)
    if status:
        return status
    print(
        f"{plural(len(documents), 'file')} scanned, {external_note}, "
        f"{resolution.ignored_links} ignored",
        file=sys.stderr,
    )
    return 1 if findings and not args.exit_zero else 0
