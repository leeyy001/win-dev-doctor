"""Tests for `wdd watch` and its change highlighting."""

from __future__ import annotations

import re

from typer.testing import CliRunner

from win_dev_doctor import cli
from win_dev_doctor.cli import app, build_watch_table
from win_dev_doctor.models import CheckResult, Status

_ANSI = re.compile(r"\x1b\[[0-9;]*m")

runner = CliRunner()


class _FakeCheck:
    def __init__(self, check_id: str, statuses: list[Status]) -> None:
        self.id = check_id
        self.name = check_id.title()
        self.category = "test"
        self._statuses = statuses
        self.calls = 0

    def run(self) -> CheckResult:
        status = self._statuses[min(self.calls, len(self._statuses) - 1)]
        self.calls += 1
        return CheckResult(self.id, self.name, self.category, status, f"{self.id} summary")


def _result(check_id: str, status: Status) -> CheckResult:
    return CheckResult(check_id, check_id.title(), "test", status, "summary")


def test_first_frame_marks_every_row_as_first_run() -> None:
    table = build_watch_table([_result("path", Status.WARN)], {}, frame=1, interval=10)
    assert table.row_count == 1
    assert table.title == "win-dev-doctor watch (frame 1, every 10s)"
    assert str(table.columns[-1]._cells[0]) == "first run"


def test_changed_status_is_highlighted() -> None:
    table = build_watch_table(
        [_result("path", Status.OK), _result("ports", Status.WARN)],
        {"path": Status.WARN, "ports": Status.WARN},
        frame=2,
        interval=5,
    )
    changes = [str(cell) for cell in table.columns[-1]._cells]
    assert changes == ["WARN → OK", ""]


def test_watch_frames_limit_and_sleep(monkeypatch) -> None:
    fake = _FakeCheck("path", [Status.WARN, Status.OK])
    monkeypatch.setattr(cli, "discover_checks", lambda selected=None: [fake])
    slept: list[float] = []
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: slept.append(seconds))

    outcome = runner.invoke(app, ["watch", "--only", "path", "--frames", "2", "--interval", "1"])
    assert outcome.exit_code == 0, outcome.output
    assert fake.calls == 2
    assert slept == [1.0]
    assert "WARN → OK" in outcome.output


def test_watch_rejects_zero_frames() -> None:
    outcome = runner.invoke(app, ["watch", "--frames", "0"])
    assert outcome.exit_code == 2
    assert "frames" in _ANSI.sub("", outcome.output)


def test_watch_rejects_unknown_sort_mode() -> None:
    outcome = runner.invoke(app, ["watch", "--sort", "bogus"])
    assert outcome.exit_code == 2
    assert "sort" in _ANSI.sub("", outcome.output)


def test_watch_without_matching_checks_exits_1(monkeypatch) -> None:
    monkeypatch.setattr(cli, "discover_checks", lambda selected=None: [])
    outcome = runner.invoke(app, ["watch", "--only", "nope", "--frames", "1"])
    assert outcome.exit_code == 1
    assert "No matching checks" in outcome.output


def test_watch_is_registered() -> None:
    names = {cmd.name or cmd.callback.__name__ for cmd in app.registered_commands}
    assert "watch" in names
