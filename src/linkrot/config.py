import math
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

from linkrot.cache import DEFAULT_TTL_SECONDS

PYPROJECT_NAME = "pyproject.toml"
# A checkout root; settings from folders above it belong to some other project.
REPOSITORY_MARKERS = (".git", ".hg")


class ConfigError(ValueError):
    """The [tool.linkrot] table, or the file holding it, cannot be used."""


@dataclass(frozen=True)
class Settings:
    ignore: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    external: bool = False
    per_host: int = 2
    retries: int = 10
    timeout: float = 10.0
    cache_ttl: float = DEFAULT_TTL_SECONDS
    # Left out of equality so that settings compare by their values alone.
    warnings: tuple[str, ...] = field(default=(), compare=False)


def _is_number(value: object) -> bool:
    # bool is an int subclass; `retries = true` is a mistake, not a count.
    return isinstance(value, int | float) and not isinstance(value, bool)


def _string_list(key: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
        raise ConfigError(f"{key} must be a list of strings")
    return tuple(value)


def _regex_list(key: str, value: object) -> tuple[str, ...]:
    patterns = _string_list(key, value)
    for pattern in patterns:
        try:
            re.compile(pattern)
        except re.error as error:
            raise ConfigError(f"{key} has an invalid regex {pattern!r}: {error}") from error
    return patterns


def _boolean(key: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{key} must be true or false")
    return value


def _count(minimum: int, key: str) -> Callable[[object], int]:
    def parse(value: object) -> int:
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            raise ConfigError(f"{key} must be a whole number of at least {minimum}")
        return value

    return parse


def _seconds(key: str, *, allow_zero: bool) -> Callable[[object], float]:
    def parse(value: object) -> float:
        bound = "zero or more" if allow_zero else "more than zero"
        message = f"{key} must be a number of seconds, {bound}"
        if not _is_number(value):
            raise ConfigError(message)
        try:
            seconds = float(value)
        except OverflowError as error:  # TOML integers have no size limit.
            raise ConfigError(message) from error
        if not math.isfinite(seconds) or seconds < 0 or (seconds == 0 and not allow_zero):
            raise ConfigError(message)
        return seconds

    return parse


_PARSERS = {
    "ignore": partial(_regex_list, "ignore"),
    "exclude": partial(_string_list, "exclude"),
    "external": partial(_boolean, "external"),
    "per_host": _count(1, "per_host"),
    "retries": _count(0, "retries"),
    "timeout": _seconds("timeout", allow_zero=False),
    "cache_ttl": _seconds("cache_ttl", allow_zero=True),
}


def _read_linkrot_table(pyproject: Path) -> dict | None:
    try:
        document = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{pyproject}: invalid TOML: {error}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"{pyproject}: cannot read: {error}") from error
    tool = document.get("tool", {})
    if not isinstance(tool, dict):
        raise ConfigError(f"{pyproject}: [tool] must be a table")
    table = tool.get("linkrot")
    if table is None:
        return None
    if not isinstance(table, dict):
        raise ConfigError(f"{pyproject}: [tool.linkrot] must be a table")
    return table


def find_config(start: Path) -> tuple[Path, dict] | None:
    """Return the nearest pyproject.toml at or above `start` that has a [tool.linkrot] table.

    A pyproject.toml without the table is skipped so that an unrelated project file in a
    subdirectory does not hide the settings of the repository around it. The search stops
    after the first directory that holds a `.git` or `.hg` entry.
    """
    start = start.resolve()
    directory = start if start.is_dir() else start.parent
    for candidate in (directory, *directory.parents):
        pyproject = candidate / PYPROJECT_NAME
        if pyproject.is_file():
            table = _read_linkrot_table(pyproject)
            if table is not None:
                return pyproject, table
        if any((candidate / marker).exists() for marker in REPOSITORY_MARKERS):
            return None
    return None


def load_settings(start: Path) -> Settings:
    """Settings from the nearest [tool.linkrot] table; defaults when there is none.

    Unknown keys are skipped, so a config written for a newer version still runs; each
    one adds a message to `Settings.warnings` for the caller to show.
    """
    found = find_config(start)
    if found is None:
        return Settings()
    pyproject, table = found
    values = {}
    warnings = []
    for key, raw in table.items():
        parser = _PARSERS.get(key)
        if parser is None:
            warnings.append(f"{pyproject}: unknown key in [tool.linkrot]: {key}")
            continue
        try:
            values[key] = parser(raw)
        except ConfigError as error:
            raise ConfigError(f"{pyproject}: [tool.linkrot] {error}") from error
    return replace(Settings(), warnings=tuple(warnings), **values)


def merge_settings(
    settings: Settings,
    *,
    ignore: list[str] | tuple[str, ...] = (),
    external: bool | None = None,
    per_host: int | None = None,
    retries: int | None = None,
    timeout: float | None = None,
    cache_ttl: float | None = None,
) -> Settings:
    """Apply command-line values over `settings`; None means the flag was not given.

    Ignore patterns from the command line are added to the configured ones.
    """
    overrides = {
        "external": external,
        "per_host": per_host,
        "retries": retries,
        "timeout": timeout,
        "cache_ttl": cache_ttl,
    }
    given = {key: value for key, value in overrides.items() if value is not None}
    return replace(settings, ignore=settings.ignore + tuple(ignore), **given)
