"""Stopped Docker Desktop must surface as a timeout, not a hang or a silent skip."""

from __future__ import annotations

import subprocess

from win_dev_doctor.checks import dev_tools, docker
from win_dev_doctor.docker_ports import list_docker_bindings
from win_dev_doctor.models import Status

ENGINE = "C:/Program Files/Docker/Docker/resources/bin/docker.exe"


def _which_docker(monkeypatch) -> None:
    monkeypatch.setattr(docker.shutil, "which", lambda binary: ENGINE)
    monkeypatch.setattr(dev_tools.shutil, "which", lambda binary: ENGINE)


def test_probe_tool_reports_missing(monkeypatch) -> None:
    monkeypatch.setattr(dev_tools.shutil, "which", lambda binary: None)
    probe = dev_tools.probe_tool("docker", ["docker", "--version"])
    assert probe.version is None
    assert probe.reason == dev_tools.PROBE_REASON_MISSING


def test_probe_tool_reports_timeout(monkeypatch) -> None:
    monkeypatch.setattr(dev_tools.shutil, "which", lambda binary: ENGINE)

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 3))

    monkeypatch.setattr(dev_tools.subprocess, "run", run)
    probe = dev_tools.probe_tool("docker", [ENGINE, "version"], timeout=1.5)
    assert probe.version is None
    assert probe.reason == dev_tools.PROBE_REASON_TIMEOUT


def test_probe_tool_reports_error_for_nonzero_exit(monkeypatch) -> None:
    monkeypatch.setattr(dev_tools.shutil, "which", lambda binary: ENGINE)
    monkeypatch.setattr(
        dev_tools.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0],
            1,
            "",
            "error during connect: open //./pipe/docker_engine: "
            "The system cannot find the file specified",
        ),
    )
    probe = dev_tools.probe_tool("docker", [ENGINE, "version"])
    assert probe.version is None
    assert probe.reason == dev_tools.PROBE_REASON_ERROR


def test_probe_tool_returns_first_line(monkeypatch) -> None:
    monkeypatch.setattr(dev_tools.shutil, "which", lambda binary: ENGINE)
    monkeypatch.setattr(
        dev_tools.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "24.0.7\nnoise", ""),
    )
    probe = dev_tools.probe_tool("docker", [ENGINE, "version"])
    assert probe.version == "24.0.7"
    assert probe.reason == dev_tools.PROBE_REASON_OK


def test_docker_check_timeout_points_at_docker_desktop(monkeypatch) -> None:
    _which_docker(monkeypatch)

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 3))

    monkeypatch.setattr(dev_tools.subprocess, "run", run)
    result = docker.DockerCheck().run()
    assert result.status is Status.WARN
    assert "did not answer within" in result.summary
    assert "Docker Desktop" in (result.fix_hint or "")


def test_docker_check_unreachable_engine_keeps_old_wording(monkeypatch) -> None:
    _which_docker(monkeypatch)
    monkeypatch.setattr(
        dev_tools.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 1, "", "Cannot connect to the Docker daemon"
        ),
    )
    result = docker.DockerCheck().run()
    assert result.status is Status.WARN
    assert result.summary == "Docker CLI found, but its engine did not respond"


def test_docker_check_reachable(monkeypatch) -> None:
    _which_docker(monkeypatch)
    monkeypatch.setattr(
        dev_tools.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "27.3.1\n", ""),
    )
    result = docker.DockerCheck().run()
    assert result.status is Status.OK
    assert "27.3.1" in result.summary


def test_list_docker_bindings_skips_second_call_after_timeout(monkeypatch) -> None:
    calls: list[list[str]] = []

    def run(*args, **kwargs):
        calls.append(list(args[0]))
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get("timeout", 3))

    monkeypatch.setattr("win_dev_doctor.docker_ports.shutil.which", lambda program: "docker.exe")
    monkeypatch.setattr("win_dev_doctor.docker_ports.subprocess.run", run)
    assert list_docker_bindings() == []
    assert len(calls) == 1
    assert calls[0][1:3] == ["context", "inspect"]


def test_list_docker_bindings_uses_timeout_constant(monkeypatch) -> None:
    seen: list[float] = []

    def run(*args, **kwargs):
        seen.append(kwargs["timeout"])
        return subprocess.CompletedProcess(args[0], 0, "", "")

    monkeypatch.setattr("win_dev_doctor.docker_ports.shutil.which", lambda program: "docker.exe")
    monkeypatch.setattr("win_dev_doctor.docker_ports.subprocess.run", run)
    list_docker_bindings()
    assert seen
    assert all(timeout == 3.0 for timeout in seen)
