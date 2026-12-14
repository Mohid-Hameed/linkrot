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
    check.add_argument(
        "--cache-ttl",
        type=_duration_seconds,
        default=DEFAULT_TTL_SECONDS,
        metavar="DURATION",
        help="how long a successful external result is reused, e.g. 90s, 30m, 24h, 7d "
        "(default: 24h)",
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
    use_cache = args.external and not args.no_cache
    try:
        cache_context = UrlCache(args.cache, args.cache_ttl) if use_cache else nullcontext()
    except sqlite3.Error as error:
        print(f"linkrot: cannot open cache {args.cache}: {error}", file=sys.stderr)
        return 2
    with cache_context as cache:
        resolution = resolve_internal(args.path, documents)
        as_json = args.format == "json"
        if not as_json:
            print(format_text(resolution.findings, args.path))
        all_findings = list(resolution.findings)
        problems = len(resolution.findings)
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
            if not as_json:
                print("\nExternal")
                print(format_text(report.findings, args.path))
            all_findings.extend(report.findings)
            problems += len(report.findings)
            external_note = (
                f"{plural(report.checked + report.cached, 'external URL')} "
                f"(cached: {report.cached}, checked: {report.checked})"
            )
        else:
            external_note = f"{plural(resolution.external_links, 'external link')} not checked"
    if as_json:
        print(format_json(len(documents), all_findings, args.path))
    if args.html is not None:
        try:
            args.html.write_text(
                format_html(len(documents), all_findings, args.path), encoding="utf-8"
            )
        except OSError as error:
            print(f"linkrot: cannot write {args.html}: {error.strerror}", file=sys.stderr)
            return 2
        # stdout carries the JSON document when --format json is used.
        print(f"report written: {args.html}", file=sys.stderr if as_json else sys.stdout)
    print(
        f"{plural(len(documents), 'file')} scanned, {external_note}, "
        f"{resolution.ignored_links} ignored",
        file=sys.stderr,
    )
    if problems and not args.exit_zero:
        return 1
    return 0
