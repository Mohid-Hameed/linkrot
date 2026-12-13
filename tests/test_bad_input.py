import os

import pytest

from linkrot.cli import main


def test_file_path_instead_of_directory_exits_two(tmp_path, capsys):
    page = tmp_path / "index.html"
    page.write_text("<a href='x.html'>x</a>")

    assert main(["check", str(page)]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_missing_directory_exits_two_even_with_exit_zero(tmp_path, capsys):
    assert main(["check", str(tmp_path / "nope"), "--exit-zero"]) == 2
    assert "not a directory" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [[], ["check"], ["check", "a", "b"], ["check", ".", "--no-such-flag"], ["bogus", "."]],
)
def test_bad_command_line_exits_two_with_usage(argv, capsys):
    with pytest.raises(SystemExit) as raised:
        main(argv)

    assert raised.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_truncated_markup_does_not_crash(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<a href='gone.html'>ok</a>\n<a href='unterminated")

    assert main(["check", str(tmp_path)]) == 1
    assert "index.html:1  broken link  gone.html" in capsys.readouterr().out


def test_binary_garbage_in_html_file_does_not_crash(tmp_path, capsys):
    (tmp_path / "index.html").write_bytes(b"\x00\xff\xfe<a href='\x80\x81'>\x00</a><<<>>>&#xZZ;")

    assert main(["check", str(tmp_path), "--exit-zero"]) == 0
    captured = capsys.readouterr()
    assert "index.html:1  broken link" in captured.out
    assert captured.out.splitlines()[-1] == "1 problem (1 broken link)"
    assert "Traceback" not in captured.err


def test_directory_named_like_html_file_is_not_read_as_a_page(tmp_path, capsys):
    (tmp_path / "weird.html").mkdir()
    (tmp_path / "index.html").write_text("<a href='weird.html'>w</a>")

    code = main(["check", str(tmp_path)])

    captured = capsys.readouterr()
    assert code == 1
    assert "index.html:1  broken link  weird.html" in captured.out
    assert "Traceback" not in captured.err


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs permission enforcement")
def test_unreadable_page_gives_clear_error_not_traceback(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<a href='gone.html'>x</a>")
    locked = tmp_path / "locked.html"
    locked.write_text("<a href='also-gone.html'>x</a>")
    locked.chmod(0)
    try:
        code = main(["check", str(tmp_path)])
    finally:
        locked.chmod(0o644)

    captured = capsys.readouterr()
    assert code != 0
    assert "locked.html" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs permission enforcement")
def test_unreadable_subdirectory_is_not_silently_reported_clean(tmp_path, capsys):
    hidden = tmp_path / "private"
    hidden.mkdir()
    (hidden / "page.html").write_text("<a href='gone.html'>x</a>")
    (tmp_path / "index.html").write_text("<p>hi</p>")
    hidden.chmod(0)
    try:
        code = main(["check", str(tmp_path)])
    finally:
        hidden.chmod(0o755)

    captured = capsys.readouterr()
    assert code != 0
    assert "private" in captured.err
