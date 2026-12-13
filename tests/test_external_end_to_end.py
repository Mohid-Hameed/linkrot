import socket
import subprocess
import sys
from pathlib import Path

from tests.http_server import Handler

REPO = Path(__file__).resolve().parent.parent


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "linkrot", *args], capture_output=True, text=True, check=False
    )


def build_mixed_site(root, base):
    (root / "docs").mkdir()
    (root / "index.html").write_text(
        f'<a href="{base}/ok">ok</a>\n<a href="missing.html">dead</a>\n'
        f'<a href="{base}/gone">gone</a>\n'
    )
    (root / "docs" / "guide.md").write_text(
        f"# Guide\n\n[ext]({base}/gone)\n[fine]({base}/ok#frag)\n[bad](#nope)\n"
        f"```\n[skip]({base}/never)\n```\n"
    )


def test_mixed_site_prints_internal_first_then_external_section(tmp_path, server):
    build_mixed_site(tmp_path, server)

    completed = run_cli("check", str(tmp_path), "--external")

    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [
        "docs/guide.md:5  missing heading  #nope",
        "index.html:2  broken link  missing.html",
        "2 problems (1 missing heading, 1 broken link)",
        "",
        "External",
        "docs/guide.md:3  external 404  " + f"{server}/gone",
        "index.html:3  external 404  " + f"{server}/gone",
        "2 problems (2 external 404s)",
    ]
    assert "2 files scanned, 2 external URLs checked" in completed.stderr


def test_links_in_code_fences_are_never_requested(tmp_path, server):
    build_mixed_site(tmp_path, server)

    run_cli("check", str(tmp_path), "--external")

    assert all(path != "/never" for _, path in Handler.requests)


def test_clean_external_run_exits_zero_and_uses_head_only(tmp_path, server):
    (tmp_path / "a.html").write_text(f'<a href="{server}/ok">x</a><img src="{server}/ok">')

    completed = run_cli("check", str(tmp_path), "--external")

    assert completed.returncode == 0
    assert completed.stdout.splitlines()[-1] == "no problems"
    assert Handler.requests == [("HEAD", "/ok")]


def test_connection_refused_is_reported_with_exit_one(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "a.html").write_text(f'<a href="http://127.0.0.1:{port}/x">x</a>')

    completed = run_cli("check", str(tmp_path), "--external", "--retries", "0", "--timeout", "2")

    assert completed.returncode == 1
    assert "a.html:1  external" in completed.stdout
    assert f"http://127.0.0.1:{port}/x" in completed.stdout


def test_retry_budget_is_shared_across_urls_in_real_run(tmp_path, server):
    links = "".join(f'<a href="{server}/boom?n={n}">b</a>' for n in range(4))
    (tmp_path / "a.html").write_text(links)

    completed = run_cli("check", str(tmp_path), "--external", "--retries", "2", "--workers", "1")

    assert completed.returncode == 1
    boom_requests = [p for _, p in Handler.requests if p.startswith("/boom")]
    assert 4 + 2 <= len(boom_requests) <= 4 * 2 + 2
    assert completed.stdout.count("  external 503  ") == 4


def test_demo_script_prints_external_404_and_exits_zero():
    completed = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "demo_external.py")],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "external 404" in completed.stdout
    assert completed.stdout.count("  external 404  ") == 1
