from linkrot.cli import main


def test_check_counts_html_files(tmp_path, capsys):
    (tmp_path / "index.html").write_text("<a href='b.html'>b</a>")
    (tmp_path / "b.html").write_text("<h1 id='top'>b</h1>")
    (tmp_path / "notes.txt").write_text("ignored")

    assert main(["check", str(tmp_path)]) == 0
    assert "scanned 2 files" in capsys.readouterr().out


def test_check_rejects_missing_directory(tmp_path, capsys):
    assert main(["check", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().err
