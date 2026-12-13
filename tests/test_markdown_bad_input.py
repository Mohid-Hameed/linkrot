import os
import time

import pytest

from linkrot.cli import main
from tests.helpers import write_site


def test_invalid_utf8_in_markdown_still_reports_missing_heading(tmp_path, capsys):
    (tmp_path / "a.md").write_bytes(b"\xff\xfe [x](b.md#nope)\n")
    write_site(tmp_path, {"b.md": "# Real\n"})

    assert main(["check", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "a.md:1  missing heading" in captured.out
    assert "Traceback" not in captured.err


def test_directory_named_like_markdown_file_is_not_read_as_a_page(tmp_path, capsys):
    (tmp_path / "notes.md").mkdir()
    write_site(tmp_path, {"README.md": "[n](notes.md)\n"})

    code = main(["check", str(tmp_path)])

    captured = capsys.readouterr()
    assert code == 1
    assert "README.md:1  broken link  notes.md" in captured.out
    assert "Traceback" not in captured.err


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_unreadable_markdown_file_exits_two_with_message(tmp_path, capsys):
    page = tmp_path / "secret.md"
    page.write_text("# Hi\n")
    page.chmod(0)
    try:
        code = main(["check", str(tmp_path), "--exit-zero"])
    finally:
        page.chmod(0o644)

    captured = capsys.readouterr()
    assert code == 2
    assert "secret.md" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize(
    "text",
    [
        "[a](foo(bar\n",
        "[a][\n[x]:\n",
        "[a](\x00x.md)\n# h\x00\n",
        "[a](<" + "x " * 5000 + "\n",
        "```\n[a](gone.md)",
        "<a id=\n<a name='x\n",
    ],
)
def test_malformed_markdown_does_not_crash(tmp_path, capsys, text):
    (tmp_path / "a.md").write_text(text, encoding="utf-8")

    code = main(["check", str(tmp_path), "--exit-zero"])

    assert code == 0
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "text",
    [
        "[" * 5000 + "]" * 5000 + "(x)\n",
        "`" * 20000 + "[a](b.md)\n",
        "[a]" * 20000 + "\n",
        "[a](" + "(" * 20000 + "\n",
        "<" * 20000 + "\n",
        "[x]: " + " " * 20000 + "\n",
        "#" * 20000 + " a\n",
        "<a " + "id=x " * 5000 + "\n",
    ],
)
def test_pathological_markdown_finishes_quickly(tmp_path, capsys, text):
    (tmp_path / "a.md").write_text(text, encoding="utf-8")

    started = time.monotonic()
    code = main(["check", str(tmp_path), "--exit-zero"])

    assert code == 0
    assert time.monotonic() - started < 5
    assert "Traceback" not in capsys.readouterr().err
