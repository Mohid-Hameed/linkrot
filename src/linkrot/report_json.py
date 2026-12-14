import json
from collections import Counter
from pathlib import Path

from linkrot.model import Finding
from linkrot.report_text import display_path
from linkrot.resolver import BROKEN_ANCHOR, BROKEN_LINK, MISSING_HEADING

EXTERNAL_PREFIX = "external "

_INTERNAL_DETAIL = {
    BROKEN_LINK: "target file not found",
    BROKEN_ANCHOR: "target page has no element with this id or name",
    MISSING_HEADING: "target document has no heading with this slug",
}


def _finding_fields(finding: Finding, resolved_root: Path) -> dict[str, str | int]:
    # External findings carry their reason ("404", "timed out") after the "external " prefix.
    if finding.kind.startswith(EXTERNAL_PREFIX):
        kind = "external"
        detail = finding.kind[len(EXTERNAL_PREFIX) :]
    else:
        kind = finding.kind
        detail = _INTERNAL_DETAIL.get(kind, kind)
    return {
        "file": display_path(finding.path, resolved_root),
        "line": finding.line,
        "kind": kind,
        "target": finding.target,
        "detail": detail,
    }


def format_json(scanned: int, findings: list[Finding], root: Path) -> str:
    """One JSON object: files scanned, every finding, and counts per kind."""
    resolved_root = root.resolve()
    broken = [_finding_fields(finding, resolved_root) for finding in findings]
    by_kind = Counter(str(entry["kind"]) for entry in broken)
    report = {
        "scanned": scanned,
        "broken": broken,
        "summary": {"problems": len(broken), "by_kind": dict(by_kind)},
    }
    return json.dumps(report, indent=2, ensure_ascii=False)
