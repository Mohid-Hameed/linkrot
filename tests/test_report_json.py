import json

from linkrot.cli import main
from tests.helpers import write_site
from tests.test_cli import SAMPLE_SITE


def run_json(capsys, *args):
    code = main(["check", *args, "--format", "json"])
    return code, json.loads(capsys.readouterr().out)


def test_sample_site_json_lists_each_finding(capsys):
    code, report = run_json(capsys, str(SAMPLE_SITE))

    assert code == 1
    assert report == {
        "scanned": 3,
        "broken": [
            {
                "file": "index.html",
                "line": 12,
                "kind": "broken link",
                "target": "missing.html",
                "detail": "target file not found",
            },
            {
                "file": "index.html",
                "line": 13,
                "kind": "broken anchor",
                "target": "guide.html#instal",
                "detail": "target page has no element with this id or name",
            },
        ],
        "summary": {"problems": 2, "by_kind": {"broken link": 1, "broken anchor": 1}},
    }


def test_clean_site_json_is_empty_and_exits_zero(tmp_path, capsys):
    write_site(tmp_path, {"index.html": "<h1 id='top'>x</h1><a href='#top'>t</a>"})

    code, report = run_json(capsys, str(tmp_path))

    assert code == 0
    assert report == {"scanned": 1, "broken": [], "summary": {"problems": 0, "by_kind": {}}}


def test_json_with_exit_zero_still_reports_problems(capsys):
    code, report = run_json(capsys, str(SAMPLE_SITE), "--exit-zero")

    assert code == 0
    assert report["summary"]["problems"] == 2


def test_json_includes_external_failures_with_their_reason(tmp_path, capsys, server):
    write_site(tmp_path, {"index.html": f"<a href='{server}/gone'>gone</a>"})

    code, report = run_json(capsys, str(tmp_path), "--external", "--no-cache")

    assert code == 1
    [finding] = report["broken"]
    assert finding["kind"] == "external"
    assert finding["detail"] == "404"
    assert finding["target"] == f"{server}/gone"
