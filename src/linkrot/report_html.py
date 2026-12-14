from html import escape
from pathlib import Path

from linkrot.model import EXTERNAL_KIND, Finding
from linkrot.report_rows import finding_row
from linkrot.report_text import plural

# Inlined into the page so the report opens from disk, offline, with no requests.
_STYLE = Path(__file__).with_name("report.css").read_text(encoding="utf-8")


def _section(heading: str, kind_class: str, rows: list[dict[str, str | int]]) -> str:
    if not rows:
        return (
            f'<section><h2 id="{kind_class}">{escape(heading)}</h2>'
            '<p class="clean">No broken links.</p></section>'
        )
    by_file: dict[str, list[dict[str, str | int]]] = {}
    for row in rows:
        by_file.setdefault(str(row["file"]), []).append(row)
    tables = []
    for file, file_rows in by_file.items():
        body = "".join(
            f'<tr><td class="line">{row["line"]}</td>'
            f"<td>{escape(str(row['kind']))}</td>"
            f'<td class="target">{escape(str(row["target"]))}</td>'
            f"<td>{escape(str(row['detail']))}</td></tr>"
            for row in file_rows
        )
        tables.append(
            f"<h3>{escape(file)} ({plural(len(file_rows), 'problem')})</h3>"
            '<div class="table-scroll"><table>'
            '<thead><tr><th scope="col">Line</th><th scope="col">Kind</th>'
            '<th scope="col">Target</th><th scope="col">Detail</th></tr></thead>'
            f"<tbody>{body}</tbody></table></div>"
        )
    return f'<section><h2 id="{kind_class}">{escape(heading)}</h2>{"".join(tables)}</section>'


def _summary_bar(internal_count: int, external_count: int) -> str:
    return "".join(
        f'<span class="{name}" style="flex-grow: {count}"></span>'
        for name, count in (("internal", internal_count), ("external", external_count))
        if count
    )


def format_html(scanned: int, findings: list[Finding], root: Path) -> str:
    """One self-contained page: a summary bar, then internal and external findings by file."""
    resolved_root = root.resolve()
    rows = [finding_row(finding, resolved_root) for finding in findings]
    external = [row for row in rows if row["kind"] == EXTERNAL_KIND]
    internal = [row for row in rows if row["kind"] != EXTERNAL_KIND]
    bar = _summary_bar(len(internal), len(external))
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>linkrot report</title>"
        f"<style>{_STYLE}</style></head><body><main>"
        "<h1>Link check report</h1>"
        f'<p class="scanned">{plural(scanned, "file")} scanned in '
        f"<code>{escape(str(resolved_root))}</code></p>"
        f'<div class="bar" role="img" aria-label="{plural(len(rows), "problem")} found">{bar}</div>'
        '<ul class="legend">'
        f'<li class="internal">{plural(len(internal), "internal problem")}</li>'
        f'<li class="external">{plural(len(external), "external problem")}</li></ul>'
        f"{_section('Internal links', 'internal', internal)}"
        f"{_section('External links', 'external', external)}"
        "</main></body></html>\n"
    )
