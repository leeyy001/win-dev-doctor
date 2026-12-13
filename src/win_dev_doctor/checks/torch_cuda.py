"""Compare the CUDA build of the active PyTorch with the installed NVIDIA driver."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass

from win_dev_doctor.models import BaseCheck, CheckResult, Status

_HAS_TORCH = (
    "import sys\n"
    "try:\n"
    "    import torch\n"
    "except Exception:\n"
    "    sys.stdout.write('no-torch')\n"
    "else:\n"
    "    sys.stdout.write(torch.__version__ + '|' + (torch.version.cuda or ''))\n"
)
_CUDA_VERSION = re.compile(r"CUDA Version\s*:\s*(\d+\.\d+)")
_PROBE_TIMEOUT_SECONDS = 20


@dataclass(frozen=True, slots=True)
class TorchBuild:
    version: str
    cuda: str | None


def _run(command: list[str], *, timeout: float) -> str | None:
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def probe_torch(python: str) -> TorchBuild | None:
    """Return the torch version and its CUDA runtime, or None when torch is absent."""
    output = _run([python, "-c", _HAS_TORCH], timeout=_PROBE_TIMEOUT_SECONDS)
    if not output:
        return None
    text = output.strip()
    if text == "no-torch" or "|" not in text:
        return None
    version, cuda = text.split("|", 1)
    return TorchBuild(version.strip(), cuda.strip() or None)


def driver_cuda(smi: str) -> str | None:
    """Parse `CUDA Version: 12.4` out of the `nvidia-smi` header."""
    output = _run([smi], timeout=5)
    if not output:
        return None
    match = _CUDA_VERSION.search(output)
    return match.group(1) if match else None


def _parts(version: str) -> tuple[int, ...]:
    out: list[int] = []
    for chunk in version.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        out.append(int(digits))
    return tuple(out)


def _newer(build: str, ceiling: str) -> bool:
    left, right = _parts(build), _parts(ceiling)
    if not left or not right:
        return False
    return left > right


class TorchCudaCheck(BaseCheck):
    id = "torch-cuda"
    name = "PyTorch CUDA build"
    category = "toolchain"
    description = "Compare the CUDA runtime a PyTorch wheel was built for with the driver's CUDA ceiling."
    order = 92

    def run(self) -> CheckResult:
        def result(status: Status, summary: str, hint: str | None = None) -> CheckResult:
            return CheckResult(
                self.id,
                self.name,
                self.category,
                status,
                summary,
                fix_hint=hint,
            )

        python = shutil.which("python")
        if not python:
            return result(Status.INFO, "Python is not on PATH, so PyTorch was not checked (skipped)")

        build = probe_torch(python)
        if build is None:
            return result(Status.INFO, "PyTorch is not installed in the active Python environment (skipped)")
        if build.cuda is None:
            return result(Status.INFO, f"PyTorch {build.version} is a CPU-only build, nothing to compare")

        smi = shutil.which("nvidia-smi")
        ceiling = driver_cuda(smi) if smi else None
        if ceiling is None:
            return result(
                Status.INFO,
                f"PyTorch {build.version} targets CUDA {build.cuda}, "
                "but no NVIDIA driver was found (skipped)",
            )

        if _newer(build.cuda, ceiling):
            return result(
                Status.WARN,
                f"PyTorch {build.version} needs CUDA {build.cuda}, driver caps out at CUDA {ceiling}",
                hint=(
                    f"Either update the NVIDIA driver to one that supports CUDA {build.cuda}, or install a "
                    f"PyTorch wheel built for cu{ceiling.replace('.', '')} "
                    "(https://pytorch.org/get-started/locally/)."
                ),
            )
        return result(
            Status.OK,
            f"PyTorch {build.version} (CUDA {build.cuda}) fits driver CUDA {ceiling}",
        )
