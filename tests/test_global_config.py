"""Tests for the user-level config file that disables checks globally."""

from __future__ import annotations

import pytest

from win_dev_doctor.project_config import (
    global_config_paths,
    load_global_config,
    load_project_config,
)


def test_user_paths_follow_apdata_and_xdg(tmp_path) -> None:
    env = {
        "APPDATA": str(tmp_path / "roaming"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        "HOME": str(tmp_path / "home"),
    }
    paths = global_config_paths(env)
    assert paths == [
        tmp_path / "roaming" / "wdd" / "config.toml",
        tmp_path / "xdg" / "wdd" / "config.toml",
    ]


def test_user_paths_fall_back_to_home_config(tmp_path) -> None:
    paths = global_config_paths({"HOME": str(tmp_path)})
    assert paths == [tmp_path / ".config" / "wdd" / "config.toml"]


def test_wdd_config_override_wins(tmp_path) -> None:
    target = tmp_path / "custom.toml"
    paths = global_config_paths({"WDD_CONFIG": str(target), "APPDATA": str(tmp_path / "roaming")})
    assert paths == [target]


def test_missing_user_config_is_empty(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("WDD_CONFIG", str(tmp_path / "absent.toml"))
    config = load_global_config()
    assert config.ignore == frozenset()
    assert config.checks is None


def test_ignore_lists_from_both_user_files_are_merged(tmp_path, monkeypatch) -> None:
    appdata = tmp_path / "roaming" / "wdd" / "config.toml"
    xdg = tmp_path / "xdg" / "wdd" / "config.toml"
    appdata.parent.mkdir(parents=True)
    xdg.parent.mkdir(parents=True)
    appdata.write_text('ignore = ["defender", "wsl"]\n', encoding="utf-8")
    xdg.write_text('[wdd]\nignore = ["ports"]\n', encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("WDD_CONFIG", raising=False)
    assert load_global_config().ignore == frozenset({"defender", "wsl", "ports"})


def test_project_ignore_adds_to_the_user_ignore(tmp_path, monkeypatch) -> None:
    user = tmp_path / "user.toml"
    user.write_text('ignore = ["defender"]\n', encoding="utf-8")
    monkeypatch.setenv("WDD_CONFIG", str(user))
    project = tmp_path / "project"
    project.mkdir()
    (project / ".wdd.toml").write_text('ignore = ["wsl"]\n', encoding="utf-8")
    assert load_project_config(project).ignore == frozenset({"defender", "wsl"})


def test_project_settings_override_the_user_defaults(tmp_path, monkeypatch) -> None:
    user = tmp_path / "user.toml"
    user.write_text(
        'checks = ["tools"]\ndev_ports = [3000]\n[ tool_versions ]\nnode = "20"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("WDD_CONFIG", str(user))
    project = tmp_path / "project"
    project.mkdir()
    (project / ".wdd.toml").write_text(
        'checks = ["path"]\ndev_ports = [8080]\n[tool_versions]\nnode = "24"\n',
        encoding="utf-8",
    )
    config = load_project_config(project)
    assert config.checks == ("path",)
    assert config.dev_ports == frozenset({8080})
    assert config.tool_versions == {"node": "24"}


def test_project_without_its_own_config_still_gets_the_user_ignore(tmp_path, monkeypatch) -> None:
    user = tmp_path / "user.toml"
    user.write_text('ignore = ["defender"]\nchecks = ["path"]\n', encoding="utf-8")
    monkeypatch.setenv("WDD_CONFIG", str(user))
    empty = tmp_path / "empty"
    empty.mkdir()
    config = load_project_config(empty)
    assert config.ignore == frozenset({"defender"})
    assert config.checks == ("path",)


def test_invalid_user_config_is_reported(tmp_path, monkeypatch) -> None:
    user = tmp_path / "user.toml"
    user.write_text('ignore = "wsl"\n', encoding="utf-8")
    monkeypatch.setenv("WDD_CONFIG", str(user))
    with pytest.raises(ValueError, match="ignore"):
        load_global_config()
