from collections import Counter
from pathlib import Path

from linkrot.model import Finding


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def display_path(path: Path, resolved_root: Path) -> str:
    """`path` relative to the already-resolved scan root, or absolute when outside it."""
    path = path.resolve()
    shown = path.relative_to(resolved_root) if path.is_relative_to(resolved_root) else path
    return shown.as_posix()


def format_text(findings: list[Finding], root: Path, ignored: int = 0) -> str:
    """One `path:line  kind  target` line per finding, then a summary line.

    An `ignored: N` line follows when user patterns skipped any links.
    """
    resolved_root = root.resolve()
    lines = []
    for finding in findings:
        shown = display_path(finding.path, resolved_root)
        lines.append(f"{shown}:{finding.line}  {finding.label}  {finding.target}")

    if findings:
        counts = Counter(finding.label for finding in findings)
        breakdown = ", ".join(plural(count, kind) for kind, count in counts.items())
        lines.append(f"{plural(len(findings), 'problem')} ({breakdown})")
    else:
        lines.append("no problems")
    if ignored:
        lines.append(f"ignored: {ignored}")
    return "\n".join(lines)
