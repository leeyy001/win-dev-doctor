"""Tests for the PyTorch CUDA build vs NVIDIA driver check."""

from __future__ import annotations

from win_dev_doctor.checks import torch_cuda
from win_dev_doctor.models import Status

SMI_HEADER = """\
Fri Dec 12 10:00:00 2026
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 560.94                 Driver Version: 560.94         CUDA Version: 12.6     |
+-----------------------------------------------------------------------------------------+
"""


def test_probe_torch_reads_version_and_cuda(monkeypatch) -> None:
    monkeypatch.setattr(
        torch_cuda, "_run", lambda command, *, timeout: "2.5.1+cu121|12.1\n"
    )
    build = torch_cuda.probe_torch("C:/Python/python.exe")
    assert build is not None
    assert build.version == "2.5.1+cu121"
    assert build.cuda == "12.1"


def test_probe_torch_returns_none_without_torch(monkeypatch) -> None:
    monkeypatch.setattr(torch_cuda, "_run", lambda command, *, timeout: "no-torch")
    assert torch_cuda.probe_torch("python") is None


def test_probe_torch_handles_cpu_only_build(monkeypatch) -> None:
    monkeypatch.setattr(torch_cuda, "_run", lambda command, *, timeout: "2.5.1|")
    build = torch_cuda.probe_torch("python")
    assert build is not None
    assert build.cuda is None


def test_probe_torch_ignores_a_failing_python(monkeypatch) -> None:
    monkeypatch.setattr(torch_cuda, "_run", lambda command, *, timeout: None)
    assert torch_cuda.probe_torch("python") is None


def test_driver_cuda_parses_the_smi_header(monkeypatch) -> None:
    monkeypatch.setattr(torch_cuda, "_run", lambda command, *, timeout: SMI_HEADER)
    assert torch_cuda.driver_cuda("nvidia-smi") == "12.6"


def test_driver_cuda_returns_none_on_unreadable_output(monkeypatch) -> None:
    monkeypatch.setattr(torch_cuda, "_run", lambda command, *, timeout: "no devices were found")
    assert torch_cuda.driver_cuda("nvidia-smi") is None


def test_newer_compares_numeric_prefixes() -> None:
    assert torch_cuda._newer("12.4", "12.1")
    assert not torch_cuda._newer("12.1", "12.6")
    assert not torch_cuda._newer("11.8", "12.6")
    assert not torch_cuda._newer("garbage", "12.6")


def _fake_env(monkeypatch, *, python="C:/Python/python.exe", smi=None, build=None, ceiling=None):
    monkeypatch.setattr(torch_cuda.shutil, "which", {"python": python, "nvidia-smi": smi}.get)
    monkeypatch.setattr(torch_cuda, "probe_torch", lambda path: build)
    monkeypatch.setattr(torch_cuda, "driver_cuda", lambda path: ceiling)


def test_reports_ok_when_the_wheel_fits_the_driver(monkeypatch) -> None:
    _fake_env(
        monkeypatch,
        smi="nvidia-smi",
        build=torch_cuda.TorchBuild("2.5.1+cu121", "12.1"),
        ceiling="12.6",
    )
    result = torch_cuda.TorchCudaCheck().run()
    assert result.status is Status.OK
    assert "2.5.1+cu121" in result.summary
    assert "12.6" in result.summary


def test_warns_when_the_wheel_needs_a_newer_driver(monkeypatch) -> None:
    _fake_env(
        monkeypatch,
        smi="nvidia-smi",
        build=torch_cuda.TorchBuild("2.6.0+cu124", "12.4"),
        ceiling="12.1",
    )
    result = torch_cuda.TorchCudaCheck().run()
    assert result.status is Status.WARN
    assert "needs CUDA 12.4" in result.summary
    assert "cu121" in (result.fix_hint or "")


def test_missing_python_is_informational(monkeypatch) -> None:
    _fake_env(monkeypatch, python=None)
    assert torch_cuda.TorchCudaCheck().run().status is Status.INFO


def test_missing_torch_is_informational(monkeypatch) -> None:
    _fake_env(monkeypatch, build=None)
    result = torch_cuda.TorchCudaCheck().run()
    assert result.status is Status.INFO
    assert "PyTorch is not installed" in result.summary


def test_cpu_only_build_is_informational(monkeypatch) -> None:
    _fake_env(monkeypatch, build=torch_cuda.TorchBuild("2.5.1", None))
    result = torch_cuda.TorchCudaCheck().run()
    assert result.status is Status.INFO
    assert "CPU-only" in result.summary


def test_cuda_build_without_a_driver_is_informational(monkeypatch) -> None:
    _fake_env(monkeypatch, build=torch_cuda.TorchBuild("2.5.1+cu121", "12.1"), smi=None)
    result = torch_cuda.TorchCudaCheck().run()
    assert result.status is Status.INFO
    assert "no NVIDIA driver" in result.summary


def test_check_is_discovered() -> None:
    from win_dev_doctor.registry import discover_checks

    assert "torch-cuda" in {check.id for check in discover_checks(include_deep=True)}
