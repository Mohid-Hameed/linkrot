from pathlib import Path

from linkrot.model import Finding
from linkrot.report_text import display_path


def finding_row(finding: Finding, resolved_root: Path) -> dict[str, str | int]:
    """The five fields the JSON and HTML reports show for one finding."""
    return {
        "file": display_path(finding.path, resolved_root),
        "line": finding.line,
        "kind": finding.kind,
        "target": finding.target,
        "detail": finding.detail,
    }
