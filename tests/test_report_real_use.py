import json
import time
from html import escape
from html.parser import HTMLParser

from linkrot.cache import UrlCache
from linkrot.model import UrlCheck
from tests.helpers import write_site
from tests.test_end_to_end import SAMPLE_SITE, run_cli

PROJECT_PAGES = {
    "index.html": (
        '<h1 id="top">Home</h1>\n'
        '<a href="posts/">Posts</a>\n'
        '<a href="posts/first.html#nope">bad anchor</a>\n'
        '<a href="gone.html?a=1&amp;b=2">gone</a>\n'
    ),
    "posts/index.html": '<a name="list"></a><a href="../index.html#top">home</a>\n',
    "posts/first.html": '<a href="/nothing/">dead directory</a>\n',
    "docs/README.md": (
        "# Title\n"
        "See [setup](setup.md#install) and [bad](setup.md#nothing) and [gone](nofile.md).\n"
        "```\n"
        "[inside a fence](ignored.md)\n"
        "```\n"
        "[ref][r]\n"
        "\n"
        "[r]: missing.md\n"
    ),
    "docs/setup.md": (
        "# Install\n## Install\n[first](#install) [second](#install-1) [third](#install-2)\n"
    ),
}

NOTHING_LISTENS = "http://127.0.0.1:1"


class _ReportTables(HTMLParser):
    """Collects the section each findings row sits in, and every src/href attribute."""

    def __init__(self):
        super().__init__()
        self.section = None
        self.rows = {"internal": [], "external": []}
        self.cells = None
        self.current_cell = None
        self.references = []
        self.bar_weights = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.references += [value for name, value in attrs if name in ("src", "href")]
        if tag == "h2":
            self.section = attributes.get("id")
        elif tag == "tr":
            self.cells = []
        elif tag in ("td", "th"):
            self.current_cell = []
        elif tag == "span" and attributes.get("class") in ("internal", "external"):
            self.bar_weights[attributes["class"]] = attributes["style"]

    def handle_data(self, data):
        if self.current_cell is not None:
            self.current_cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.current_cell is not None:
            self.cells.append("".join(self.current_cell))
            self.current_cell = None
        elif tag == "tr" and self.cells and self.section in self.rows and self.cells[0].isdigit():
            self.rows[self.section].append(self.cells)
            self.cells = None


def parse_report(text):
    tables = _ReportTables()
    tables.feed(text)
    return tables


def text_findings(stdout):
    """(file, line, kind, target) for each `file:line  kind  target` row of the text report."""
    found = []
    for row in stdout.split("\nExternal")[0].splitlines()[:-1]:
        location, kind, target = row.split("  ", 2)
        file, line = location.rsplit(":", 1)
        found.append((file, int(line), kind, target))
    return found


def test_json_and_text_describe_the_same_findings_for_a_mixed_site_and_docs_tree(tmp_path):
    write_site(tmp_path, PROJECT_PAGES)

    as_text = run_cli("check", str(tmp_path))
    as_json = run_cli("check", str(tmp_path), "--format", "json")

    assert as_text.returncode == as_json.returncode == 1
    report = json.loads(as_json.stdout)
    assert report["scanned"] == 5
    assert [
        (entry["file"], entry["line"], entry["kind"], entry["target"]) for entry in report["broken"]
    ] == text_findings(as_text.stdout)
    assert {entry["kind"] for entry in report["broken"]} == {
        "broken link",
        "broken anchor",
        "missing heading",
    }
    assert [entry["target"] for entry in report["broken"] if entry["file"] == "docs/setup.md"] == [
        "#install-2"
    ]
    assert report["summary"] == {
        "problems": len(report["broken"]),
        "by_kind": {"broken link": 4, "broken anchor": 1, "missing heading": 2},
    }
    assert as_json.stderr.strip().endswith("0 ignored")


def test_documented_html_command_prints_the_announcement_and_exits_zero(tmp_path):
    completed = run_cli(
        "check", str(SAMPLE_SITE), "--exit-zero", "--html", "report.html", cwd=tmp_path
    )

    assert completed.returncode == 0
    assert "report written: report.html" in completed.stdout
    assert "index.html:12  broken link  missing.html" in completed.stdout
    assert "<!DOCTYPE html>" in (tmp_path / "report.html").read_text(encoding="utf-8")


def seed_ok(cache_file, *urls):
    """Leave results behind as a run a minute ago would; nothing listens on these URLs."""
    with UrlCache(cache_file, clock=lambda: time.time() - 60) as cache:
        for url in urls:
            cache.put(url, UrlCheck(status=200, error=None))


def write_external_site(root):
    write_site(
        root,
        {
            "index.html": (
                '<a href="missing.html">a</a>\n'
                f'<a href="{NOTHING_LISTENS}/fine">fine</a>\n'
                f'<a href="{NOTHING_LISTENS}/dead?x=1&amp;y=2">dead</a>\n'
            ),
            "docs/guide.md": f"[again]({NOTHING_LISTENS}/fine#top)\n[bad](#nope)\n",
        },
    )


def test_json_with_external_and_cache_is_identical_on_a_rerun_and_stdout_stays_pure(tmp_path):
    write_external_site(tmp_path / "site")
    seed_ok(tmp_path / "cache.sqlite", f"{NOTHING_LISTENS}/fine")
    command = [
        "check",
        str(tmp_path / "site"),
        "--external",
        "--format",
        "json",
        "--retries",
        "0",
        "--timeout",
        "2",
        "--cache",
        str(tmp_path / "cache.sqlite"),
    ]

    first = run_cli(*command)
    second = run_cli(*command)

    assert first.returncode == second.returncode == 1
    assert json.loads(first.stdout) == json.loads(second.stdout)
    report = json.loads(second.stdout)
    assert [(entry["file"], entry["kind"]) for entry in report["broken"]] == [
        ("docs/guide.md", "missing heading"),
        ("index.html", "broken link"),
        ("index.html", "external"),
    ]
    external = report["broken"][-1]
    assert external["target"] == f"{NOTHING_LISTENS}/dead?x=1&y=2"
    assert external["line"] == 3
    assert external["detail"]
    assert report["summary"]["by_kind"] == {
        "missing heading": 1,
        "broken link": 1,
        "external": 1,
    }
    assert "(cached: 1, checked: 1)" in first.stderr
    assert "(cached: 1, checked: 1)" in second.stderr


def test_html_report_rows_match_the_json_findings_section_by_section(tmp_path):
    write_external_site(tmp_path / "site")
    seed_ok(tmp_path / "cache.sqlite", f"{NOTHING_LISTENS}/fine")
    report_path = tmp_path / "report.html"
    arguments = [
        "check",
        str(tmp_path / "site"),
        "--external",
        "--retries",
        "0",
        "--timeout",
        "2",
        "--cache",
        str(tmp_path / "cache.sqlite"),
    ]

    as_json = json.loads(run_cli(*arguments, "--format", "json").stdout)
    run_cli(*arguments, "--html", str(report_path))
    tables = parse_report(report_path.read_text(encoding="utf-8"))

    for section, is_wanted in (
        ("internal", lambda entry: entry["kind"] != "external"),
        ("external", lambda entry: entry["kind"] == "external"),
    ):
        wanted = [entry for entry in as_json["broken"] if is_wanted(entry)]
        assert wanted
        assert sorted(
            (int(row[0]), row[1], row[2], row[3]) for row in tables.rows[section]
        ) == sorted(
            (entry["line"], entry["kind"], entry["target"], entry["detail"]) for entry in wanted
        )
    assert f"flex-grow: {len(tables.rows['internal'])}" in tables.bar_weights["internal"]
    assert f"flex-grow: {len(tables.rows['external'])}" in tables.bar_weights["external"]
    assert [ref for ref in tables.references if ref.startswith(("http:", "https:", "//"))] == []


def test_rerunning_after_fixing_the_site_replaces_the_old_report(tmp_path):
    site = tmp_path / "site"
    write_site(site, {"index.html": '<a href="old-page.html">x</a>'})
    report = tmp_path / "report.html"

    first = run_cli("check", str(site), "--html", str(report))
    (site / "old-page.html").write_text("<p>back</p>", encoding="utf-8")
    second = run_cli("check", str(site), "--html", str(report))

    page = report.read_text(encoding="utf-8")
    assert first.returncode == 1
    assert second.returncode == 0
    assert "old-page.html" not in page
    assert "0 internal problems" in page


def test_hostile_markdown_and_html_links_survive_a_real_run_escaped_in_both_formats(tmp_path):
    write_site(
        tmp_path / "tree",
        {
            "page.html": '<a href="x&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;.html">t</a>',
            "notes.md": "[t](<../<img src=x onerror=alert(1)>.md>)\n",
        },
    )
    report = tmp_path / "report.html"

    completed = run_cli("check", str(tmp_path / "tree"), "--format", "json", "--html", str(report))

    page = report.read_text(encoding="utf-8")
    targets = [entry["target"] for entry in json.loads(completed.stdout)["broken"]]
    assert len(targets) == 2
    assert any("<script>" in target for target in targets)
    assert any("<img" in target for target in targets)
    assert "<script" not in page
    assert "<img" not in page
    assert all(escape(target) in page for target in targets), (targets, page)


def test_relative_root_json_names_files_without_dot_prefix_and_ignores_the_launch_directory(
    tmp_path,
):
    write_site(tmp_path / "docs", {"guide/index.md": "[up](../missing.md)\n"})

    completed = run_cli("check", "docs", "--format", "json", cwd=tmp_path)

    [finding] = json.loads(completed.stdout)["broken"]
    assert finding["file"] == "guide/index.md"
    assert finding["line"] == 1
    assert finding["target"] == "../missing.md"
