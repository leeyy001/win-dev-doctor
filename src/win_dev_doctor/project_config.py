"""Read optional user and project settings for win-dev-doctor."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

_VERSION_PREFIX = re.compile(r"\d+(?:\.\d+)*")


@dataclass(slots=True)
class ProjectConfig:
    checks: tuple[str, ...] | None = None
    ignore: frozenset[str] = frozenset()
    dev_ports: frozenset[int] | None = None
    tool_versions: dict[str, str] = field(default_factory=dict)


def _check_ids(data: dict[str, Any], key: str) -> tuple[str, ...] | None:
    if key not in data:
        return None
    values = data[key]
    if not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
        raise ValueError(f"{key} must be an array of nonempty check IDs")
    return tuple(dict.fromkeys(item.strip().lower() for item in values))


def global_config_paths(env: dict[str, str] | None = None) -> list[Path]:
    """Candidate user-level config files, in precedence order.

    `WDD_CONFIG` wins outright; otherwise `%APPDATA%\\wdd\\config.toml` (Windows) and
    `$XDG_CONFIG_HOME/wdd/config.toml` (or `~/.config/wdd/config.toml`) are both consulted.
    """
    environ = os.environ if env is None else env
    override = environ.get("WDD_CONFIG")
    if override:
        return [Path(override)]
    paths: list[Path] = []
    appdata = environ.get("APPDATA")
    if appdata:
        paths.append(Path(appdata) / "wdd" / "config.toml")
    xdg = environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path(environ.get("HOME") or Path.home()) / ".config"
    paths.append(base / "wdd" / "config.toml")
    return paths


def _read_table(path: Path) -> dict[str, Any]:
    inline = tomllib.loads(path.read_text(encoding="utf-8"))
    data = inline.get("wdd", inline)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: win-dev-doctor settings must be a TOML table")
    return data


def _validated(data: dict[str, Any]) -> ProjectConfig:
    ports = data.get("dev_ports")
    if ports is not None and (
        not isinstance(ports, list) or any(type(port) is not int or not 1 <= port <= 65535 for port in ports)
    ):
        raise ValueError("dev_ports must be an array of integers from 1 to 65535")
    versions = data.get("tool_versions", {})
    if not isinstance(versions, dict) or any(
        not isinstance(value, str) or not _VERSION_PREFIX.fullmatch(value) for value in versions.values()
    ):
        raise ValueError(
            "tool_versions must be a TOML table of numeric version prefixes, such as '24' or '24.14'"
        )
    return ProjectConfig(
        checks=_check_ids(data, "checks"),
        ignore=frozenset(_check_ids(data, "ignore") or ()),
        dev_ports=frozenset(ports) if ports is not None else None,
        tool_versions=versions,
    )


def load_global_config(env: dict[str, str] | None = None) -> ProjectConfig:
    """Merge every readable user-level config; `ignore` lists accumulate."""
    merged = ProjectConfig()
    seen = False
    for path in global_config_paths(env):
        if not path.is_file():
            continue
        seen = True
        found = _validated(_read_table(path))
        merged = ProjectConfig(
            checks=found.checks if found.checks is not None else merged.checks,
            ignore=merged.ignore | found.ignore,
            dev_ports=found.dev_ports if found.dev_ports is not None else merged.dev_ports,
            tool_versions={**merged.tool_versions, **found.tool_versions},
        )
    return merged if seen else ProjectConfig()


def load_project_config(directory: Path | None = None) -> ProjectConfig:
    """Read .wdd.toml first, falling back to pyproject.toml's tool table, on top of the user config."""
    global_settings = load_global_config()
    root = Path.cwd() if directory is None else directory
    local_config = root / ".wdd.toml"
    project_config = root / "pyproject.toml"
    if local_config.is_file():
        local = _validated(_read_table(local_config))
    elif project_config.is_file():
        text = project_config.read_text(encoding="utf-8")
        if "win-dev-doctor" not in text:
            return global_settings
        tools = tomllib.loads(text).get("tool", {})
        data = tools.get("win-dev-doctor", {}) if isinstance(tools, dict) else {}
        local = _validated(data) if isinstance(data, dict) else ProjectConfig()
    else:
        return global_settings

    return ProjectConfig(
        checks=local.checks if local.checks is not None else global_settings.checks,
        ignore=global_settings.ignore | local.ignore,
        dev_ports=local.dev_ports if local.dev_ports is not None else global_settings.dev_ports,
        tool_versions={**global_settings.tool_versions, **local.tool_versions},
    )
