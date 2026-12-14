import pytest

from linkrot.cli import main
from tests.helpers import needs_permissions, write_site


def project_with_config(tmp_path, config_text):
    (tmp_path / "pyproject.toml").write_text(config_text, encoding="utf-8")
    site = tmp_path / "site"
    write_site(site, {"index.html": '<a href="gone.html">gone</a>'})
    return site


def assert_refused(code, capsys, *expected):
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "Traceback" not in captured.err
    for text in expected:
        assert text in captured.err


@pytest.mark.parametrize("tool_value", ["5", '"linkrot"', "[1, 2]"])
def test_tool_key_that_is_not_a_table_exits_two_instead_of_crashing(tmp_path, capsys, tool_value):
    site = project_with_config(tmp_path, f"tool = {tool_value}\n")
    code = main(["check", str(site), "--exit-zero"])
    assert_refused(code, capsys, "pyproject.toml")


@pytest.mark.parametrize("key", ["timeout", "cache_ttl"])
def test_integer_too_large_for_a_float_exits_two_instead_of_crashing(tmp_path, capsys, key):
    site = project_with_config(tmp_path, f"[tool.linkrot]\n{key} = 1{'0' * 400}\n")
    code = main(["check", str(site), "--exit-zero"])
    assert_refused(code, capsys, key)


def test_config_that_is_not_utf8_exits_two_naming_the_file(tmp_path, capsys):
    site = project_with_config(tmp_path, "")
    (tmp_path / "pyproject.toml").write_bytes(b"[tool.linkrot]\nignore = ['\xff\xfe']\n")
    code = main(["check", str(site), "--exit-zero"])
    assert_refused(code, capsys, str(tmp_path / "pyproject.toml"))


@needs_permissions
def test_unreadable_config_exits_two_naming_the_file(tmp_path, capsys):
    site = project_with_config(tmp_path, "[tool.linkrot]\nretries = 1\n")
    config = tmp_path / "pyproject.toml"
    config.chmod(0o000)
    try:
        code = main(["check", str(site)])
    finally:
        config.chmod(0o644)
    assert_refused(code, capsys, "cannot read", "pyproject.toml")


@pytest.mark.parametrize(
    "line",
    ['ignore = "gone"', "[tool.linkrot.ignore]\nname = 1", "exclude = [1]", 'external = "yes"'],
)
def test_wrongly_typed_config_value_prints_nothing_to_stdout_in_json_mode(tmp_path, capsys, line):
    body = line if line.startswith("[") else f"[tool.linkrot]\n{line}\n"
    site = project_with_config(tmp_path, body)
    code = main(["check", str(site), "--format", "json", "--exit-zero"])
    assert_refused(code, capsys, "linkrot:")


def test_invalid_ignore_flag_beside_a_valid_config_prints_no_report(tmp_path, capsys):
    site = project_with_config(tmp_path, '[tool.linkrot]\nignore = ["gone"]\n')
    code = main(["check", str(site), "--ignore", "[unclosed", "--exit-zero"])
    assert_refused(code, capsys, "invalid --ignore regex")


def test_ignore_flag_without_a_value_is_a_usage_error(tmp_path, capsys):
    site = project_with_config(tmp_path, "")
    with pytest.raises(SystemExit) as exit_info:
        main(["check", str(site), "--ignore"])
    assert exit_info.value.code == 2
    assert "--ignore" in capsys.readouterr().err
