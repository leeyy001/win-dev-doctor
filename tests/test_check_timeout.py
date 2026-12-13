"""Tests for the configurable per-check timeout (--timeout / WDD_CHECK_TIMEOUT)."""

from __future__ import annotations

import json
from threading import Event

import pytest
from typer.testing import CliRunner

from win_dev_doctor import cli
from win_dev_doctor.cli import app
from win_dev_doctor.models import BaseCheck, CheckResult, Status


class FastCheck(BaseCheck):
    id = "fast"
    name = "Fast"
    category = "test"

    def run(self) -> CheckResult:
        return CheckResult(self.id, self.name, self.category, Status.OK, "fast result")


def make_slow_check(release: Event) -> BaseCheck:
    class SlowCheck(BaseCheck):
        id = "slow"
        name = "Slow"
        category = "test"

        def run(self) -> CheckResult:
            release.wait(timeout=10)
            return CheckResult(self.id, self.name, self.category, Status.OK, "slow result")

    return SlowCheck()


def test_timeout_flag_fails_a_slow_check(monkeypatch) -> None:
    release = Event()
    monkeypatch.delenv(cli._TIMEOUT_ENV_VAR, raising=False)
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [FastCheck(), make_slow_check(release)])

    result = CliRunner().invoke(app, ["check", "--json", "--timeout", "0.05"])

    assert result.exit_code == 0
    checks = json.loads(result.output)
    assert [check["id"] for check in checks] == ["fast", "slow"]
    assert [check["status"] for check in checks] == ["ok", "fail"]
    assert checks[1]["summary"] == "Timed out after 0.05s"
    release.set()


def test_env_var_sets_the_timeout(monkeypatch) -> None:
    release = Event()
    monkeypatch.setenv(cli._TIMEOUT_ENV_VAR, "0.05")
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [make_slow_check(release)])

    result = CliRunner().invoke(app, ["check", "--json"])

    assert result.exit_code == 0
    checks = json.loads(result.output)
    assert checks[0]["status"] == "fail"
    assert checks[0]["summary"] == "Timed out after 0.05s"
    release.set()


def test_flag_overrides_the_env_var(monkeypatch) -> None:
    monkeypatch.setenv(cli._TIMEOUT_ENV_VAR, "0.001")
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [FastCheck()])

    result = CliRunner().invoke(app, ["check", "--json", "--timeout", "30"])

    assert result.exit_code == 0
    checks = json.loads(result.output)
    assert checks[0]["status"] == "ok"


def test_no_timeout_keeps_the_unlimited_default(monkeypatch) -> None:
    monkeypatch.delenv(cli._TIMEOUT_ENV_VAR, raising=False)
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [FastCheck()])

    result = CliRunner().invoke(app, ["check", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.output)[0]["status"] == "ok"


def test_timeout_applies_to_parallel_runs(monkeypatch) -> None:
    release = Event()
    monkeypatch.delenv(cli._TIMEOUT_ENV_VAR, raising=False)
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [FastCheck(), make_slow_check(release)])

    result = CliRunner().invoke(app, ["check", "--json", "--parallel", "--timeout", "0.05"])

    assert result.exit_code == 0
    checks = json.loads(result.output)
    assert [check["id"] for check in checks] == ["fast", "slow"]
    assert [check["status"] for check in checks] == ["ok", "fail"]
    release.set()


def test_timed_out_check_still_fails_a_strict_run(monkeypatch) -> None:
    release = Event()
    monkeypatch.delenv(cli._TIMEOUT_ENV_VAR, raising=False)
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [make_slow_check(release)])

    result = CliRunner().invoke(app, ["check", "--strict", "--timeout", "0.05"])

    assert result.exit_code == 1
    release.set()


@pytest.mark.parametrize("value", ["0", "-2", "3601", "abc", "nan", "inf"])
def test_invalid_timeout_flag_is_rejected(monkeypatch, value: str) -> None:
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [FastCheck()])

    result = CliRunner().invoke(app, ["check", "--timeout", value])

    assert result.exit_code == 2


@pytest.mark.parametrize("value", ["0", "-2", "3601", "abc", "nan", "inf"])
def test_invalid_env_timeout_is_rejected(monkeypatch, value: str) -> None:
    monkeypatch.setattr(cli, "discover_checks", lambda selected: [FastCheck()])
    monkeypatch.setenv(cli._TIMEOUT_ENV_VAR, value)

    result = CliRunner().invoke(app, ["check"])

    assert result.exit_code == 2
    assert cli._TIMEOUT_ENV_VAR in result.output
