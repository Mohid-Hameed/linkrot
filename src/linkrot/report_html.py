from html import escape
from pathlib import Path

from linkrot.model import Finding
from linkrot.report_json import finding_fields
from linkrot.report_text import plural

# Everything is inline so the file opens from disk, offline, with no requests.
_STYLE = """
:root {
  color-scheme: light dark;
  --paper: #f2f4f6; --panel: #ffffff; --ink: #16212b; --muted: #54626f; --rule: #d2d9df;
  --internal: #a8321f; --external: #1f5f9f;
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #12181e; --panel: #1a222a; --ink: #e6ebef; --muted: #9aa8b4; --rule: #2e3943;
    --internal: #f08a73; --external: #7db4ea;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--paper); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
}
a { color: inherit; }
a:focus-visible { outline: 2px solid var(--external); outline-offset: 2px; }
main { max-width: 64rem; margin: 0 auto; padding: 2.5rem 1.25rem 4rem; }
h1 { font-size: 1.75rem; line-height: 1.2; margin: 0 0 0.25rem; text-wrap: balance; }
h2 { font-size: 1.25rem; margin: 2.5rem 0 0.75rem; }
h3 { font-size: 1rem; margin: 1.5rem 0 0.5rem; overflow-wrap: anywhere; }
.scanned { color: var(--muted); margin: 0 0 1.5rem; }
.bar { display: flex; height: 0.75rem; background: var(--rule); border-radius: 0.375rem;
  overflow: hidden; }
.bar span { display: block; min-width: 0.25rem; }
.bar .internal { background: var(--internal); }
.bar .external { background: var(--external); }
.legend { display: flex; flex-wrap: wrap; gap: 0.25rem 1.5rem; margin: 0.75rem 0 0; padding: 0;
  list-style: none; font-variant-numeric: tabular-nums; }
.legend li::before { content: ""; display: inline-block; width: 0.75rem; height: 0.75rem;
  margin-right: 0.5rem; border-radius: 0.125rem; background: var(--rule); }
.legend .internal::before { background: var(--internal); }
.legend .external::before { background: var(--external); }
.clean { margin: 0; padding: 1rem; background: var(--panel); border: 1px solid var(--rule);
  border-radius: 0.375rem; color: var(--muted); }
.table-scroll { overflow-x: auto; background: var(--panel); border: 1px solid var(--rule);
  border-radius: 0.375rem; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 0.5rem 0.75rem; text-align: left; vertical-align: top;
  border-bottom: 1px solid var(--rule); }
tr:last-child td { border-bottom: 0; }
th { font-weight: 600; color: var(--muted); font-size: 0.875rem; }
td.line { font-variant-numeric: tabular-nums; width: 4rem; }
td.target { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  font-size: 0.875rem; overflow-wrap: anywhere; }
"""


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


def format_html(scanned: int, findings: list[Finding], root: Path) -> str:
    """One self-contained page: a summary bar, then internal and external findings by file."""
    resolved_root = root.resolve()
    rows = [finding_fields(finding, resolved_root) for finding in findings]
    external = [row for row in rows if row["kind"] == "external"]
    internal = [row for row in rows if row["kind"] != "external"]
    bar = "".join(
        f'<span class="{name}" style="flex-grow: {len(group)}"></span>'
        for name, group in (("internal", internal), ("external", external))
        if group
    )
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
