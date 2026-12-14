import pytest

from linkrot.cache import DEFAULT_TTL_SECONDS
from linkrot.config import ConfigError, Settings, find_config, load_settings, merge_settings


def write_pyproject(directory, body):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "pyproject.toml").write_text(body, encoding="utf-8")


def test_no_pyproject_gives_defaults(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    assert load_settings(site) == Settings()
    assert Settings().cache_ttl == DEFAULT_TTL_SECONDS


def test_every_key_is_read(tmp_path):
    write_pyproject(
        tmp_path,
        """
[tool.linkrot]
ignore = ["missing\\\\.html", "^https://example\\\\.com"]
exclude = ["drafts/*", "**/*.draft.md"]
external = true
per_host = 4
retries = 0
timeout = 2.5
cache_ttl = 3600
""",
    )
    assert load_settings(tmp_path) == Settings(
        ignore=("missing\\.html", "^https://example\\.com"),
        exclude=("drafts/*", "**/*.draft.md"),
        external=True,
        per_host=4,
        retries=0,
        timeout=2.5,
        cache_ttl=3600.0,
    )


def test_partial_table_keeps_defaults_for_other_keys(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot]\nretries = 3\n")
    assert load_settings(tmp_path) == Settings(retries=3)


def test_pyproject_is_found_by_walking_up_from_a_nested_path(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot]\nper_host = 5\n")
    nested = tmp_path / "build" / "html"
    nested.mkdir(parents=True)
    assert load_settings(nested).per_host == 5


def test_nearest_pyproject_with_the_table_wins(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot]\nper_host = 5\n")
    write_pyproject(tmp_path / "site", "[tool.linkrot]\nper_host = 7\n")
    assert load_settings(tmp_path / "site").per_host == 7


def test_pyproject_without_the_table_does_not_hide_the_one_above(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot]\nper_host = 5\n")
    write_pyproject(tmp_path / "site", '[project]\nname = "site"\n')
    found = find_config(tmp_path / "site")
    assert found is not None
    assert found[0] == (tmp_path / "pyproject.toml").resolve()
    assert load_settings(tmp_path / "site").per_host == 5


def test_scanned_path_may_be_a_file(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot]\nretries = 1\n")
    page = tmp_path / "index.html"
    page.write_text("", encoding="utf-8")
    assert load_settings(page).retries == 1


def test_unknown_key_warns_and_known_keys_still_apply(tmp_path, capsys):
    write_pyproject(tmp_path, "[tool.linkrot]\nretries = 3\nfollow_redirects = true\n")
    settings = load_settings(tmp_path)
    assert settings.retries == 3
    captured = capsys.readouterr()
    assert "unknown key" in captured.err
    assert "follow_redirects" in captured.err
    assert str(tmp_path.resolve() / "pyproject.toml") in captured.err
    assert captured.out == ""


def test_known_keys_do_not_warn(tmp_path, capsys):
    write_pyproject(tmp_path, "[tool.linkrot]\nretries = 3\n")
    load_settings(tmp_path)
    assert capsys.readouterr().err == ""


def test_command_line_values_override_config(tmp_path):
    base = Settings(external=False, per_host=4, retries=3, timeout=5.0, cache_ttl=60.0)
    merged = merge_settings(base, external=True, per_host=1, retries=0, timeout=1.0, cache_ttl=0.0)
    assert merged == Settings(external=True, per_host=1, retries=0, timeout=1.0, cache_ttl=0.0)


def test_flags_not_given_keep_config_values():
    base = Settings(external=True, per_host=4, retries=3, timeout=5.0, cache_ttl=60.0)
    assert merge_settings(base) == base


def test_zero_on_the_command_line_still_overrides():
    assert merge_settings(Settings(retries=5), retries=0).retries == 0


def test_command_line_ignore_patterns_are_added_to_config_ones():
    base = Settings(ignore=("a",), exclude=("drafts/*",))
    merged = merge_settings(base, ignore=["b", "c"])
    assert merged.ignore == ("a", "b", "c")
    assert merged.exclude == ("drafts/*",)


def test_config_then_flags_end_to_end(tmp_path):
    write_pyproject(tmp_path, '[tool.linkrot]\nignore = ["a"]\nper_host = 4\ntimeout = 3\n')
    merged = merge_settings(load_settings(tmp_path), ignore=["b"], timeout=9.0)
    assert (merged.ignore, merged.per_host, merged.timeout) == (("a", "b"), 4, 9.0)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ('ignore = "missing"', "ignore must be a list of strings"),
        ("ignore = [1]", "ignore must be a list of strings"),
        ('ignore = ["("]', "invalid regex"),
        ('exclude = "drafts"', "exclude must be a list of strings"),
        ('external = "yes"', "external must be true or false"),
        ("per_host = 0", "per_host must be a whole number of at least 1"),
        ("per_host = 1.5", "per_host must be a whole number of at least 1"),
        ("retries = -1", "retries must be a whole number of at least 0"),
        ("retries = true", "retries must be a whole number of at least 0"),
        ("timeout = 0", "timeout must be a number of seconds"),
        ('timeout = "10"', "timeout must be a number of seconds"),
        ("timeout = inf", "timeout must be a number of seconds"),
        ("cache_ttl = -5", "cache_ttl must be a number of seconds"),
    ],
)
def test_bad_values_raise_a_config_error_naming_the_key(tmp_path, line, message):
    write_pyproject(tmp_path, f"[tool.linkrot]\n{line}\n")
    with pytest.raises(ConfigError, match=message) as raised:
        load_settings(tmp_path)
    assert "pyproject.toml" in str(raised.value)


def test_zero_cache_ttl_is_allowed(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot]\ncache_ttl = 0\n")
    assert load_settings(tmp_path).cache_ttl == 0.0


def test_invalid_toml_raises_a_config_error(tmp_path):
    write_pyproject(tmp_path, "[tool.linkrot\n")
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_settings(tmp_path)


def test_linkrot_that_is_not_a_table_raises_a_config_error(tmp_path):
    write_pyproject(tmp_path, '[tool]\nlinkrot = "x"\n')
    with pytest.raises(ConfigError, match="must be a table"):
        load_settings(tmp_path)


def test_search_stops_at_a_git_directory(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.linkrot]\nretries = 3\n", encoding="utf-8")
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    site = checkout / "site"
    site.mkdir()
    assert find_config(site) is None
    assert load_settings(site) == Settings()


def test_config_in_the_directory_with_the_marker_is_still_found(tmp_path):
    (tmp_path / ".hg").mkdir()
    (tmp_path / "pyproject.toml").write_text("[tool.linkrot]\nretries = 3\n", encoding="utf-8")
    site = tmp_path / "site"
    site.mkdir()
    assert load_settings(site).retries == 3
