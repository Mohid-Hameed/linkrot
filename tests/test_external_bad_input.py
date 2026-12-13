import pytest

from linkrot.cli import main
from tests.helpers import write_site

UNREACHABLE = "http://127.0.0.1:9/ok"


def run_external(tmp_path, capsys, *options):
    write_site(tmp_path, {"index.html": f'<a href="{UNREACHABLE}">ok</a>'})
    try:
        status = main(["check", str(tmp_path), "--external", "--retries=0", *options])
    except SystemExit as stopped:
        status = stopped.code
    return status, capsys.readouterr()


@pytest.mark.parametrize(
    ("option", "name"),
    [
        ("--timeout=0", "timeout"),
        ("--timeout=nan", "timeout"),
        ("--per-host=-2", "per-host"),
        ("--workers=0", "workers"),
        ("--retries=-1", "retries"),
    ],
)
def test_out_of_range_option_values_are_rejected_with_status_two(tmp_path, capsys, option, name):
    status, captured = run_external(tmp_path, capsys, option)

    assert status == 2
    assert name in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("option", ["--timeout", "--per-host", "--workers", "--retries"])
def test_non_numeric_option_values_exit_two_with_usage(tmp_path, capsys, option):
    status, captured = run_external(tmp_path, capsys, option, "many")

    assert status == 2
    assert "usage:" in captured.err


def test_fractional_per_host_exits_two_with_usage(tmp_path, capsys):
    status, captured = run_external(tmp_path, capsys, "--per-host", "1.5")

    assert status == 2
    assert "usage:" in captured.err


@pytest.mark.parametrize("target", ["http://[::1/x", "http://a b/", "http:///nohost"])
def test_malformed_external_urls_become_findings_not_crashes(tmp_path, capsys, target):
    write_site(tmp_path, {"index.html": f'<a href="{target}">x</a>'})

    assert main(["check", str(tmp_path), "--external", "--retries", "0"]) == 1
    captured = capsys.readouterr()
    assert "index.html:1  external " in captured.out
    assert "Traceback" not in captured.err


def test_missing_directory_with_external_exits_two(tmp_path, capsys):
    assert main(["check", str(tmp_path / "gone"), "--external"]) == 2
    assert "not a directory" in capsys.readouterr().err
