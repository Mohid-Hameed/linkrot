import json
from collections import Counter
from pathlib import Path

from linkrot.model import Finding
from linkrot.report_rows import finding_row


def format_json(scanned: int, findings: list[Finding], root: Path, ignored: int = 0) -> str:
    """One JSON object: files scanned, findings, counts per kind and the ignored-link count."""
    resolved_root = root.resolve()
    broken = [finding_row(finding, resolved_root) for finding in findings]
    by_kind = Counter(str(entry["kind"]) for entry in broken)
    report = {
        "scanned": scanned,
        "broken": broken,
        "summary": {"problems": len(broken), "by_kind": dict(by_kind), "ignored": ignored},
    }
    return json.dumps(report, indent=2, ensure_ascii=False)
