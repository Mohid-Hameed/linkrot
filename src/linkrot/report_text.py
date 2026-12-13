from collections import Counter
from pathlib import Path

from linkrot.model import Finding


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def format_text(findings: list[Finding], root: Path) -> str:
    """One `path:line  kind  target` line per finding, then a summary line."""
    resolved_root = root.resolve()
    lines = []
    for finding in findings:
        path = finding.path.resolve()
        shown = path.relative_to(resolved_root) if path.is_relative_to(resolved_root) else path
        lines.append(f"{shown.as_posix()}:{finding.line}  {finding.kind}  {finding.target}")

    if not findings:
        lines.append("no problems")
        return "\n".join(lines)

    counts = Counter(finding.kind for finding in findings)
    breakdown = ", ".join(_plural(count, kind) for kind, count in counts.items())
    lines.append(f"{_plural(len(findings), 'problem')} ({breakdown})")
    return "\n".join(lines)
