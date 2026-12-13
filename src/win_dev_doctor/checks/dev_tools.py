"""Detect common Windows developer toolchain binaries and versions."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass

from win_dev_doctor.models import BaseCheck, CheckResult, Status

TOOL_SPECS: tuple[tuple[str, list[str]], ...] = (
    ("git", ["git", "--version"]),
    ("python", ["python", "--version"]),
    ("uv", ["uv", "--version"]),
    ("node", ["node", "--version"]),
    ("npm", ["npm", "--version"]),
    ("rustc", ["rustc", "--version"]),
    ("go", ["go", "version"]),
    ("docker", ["docker", "--version"]),
    ("winget", ["winget", "--version"]),
    ("pwsh", ["pwsh", "--version"]),
)
_TOOL_VERSION = re.compile(r"(?<![\w.])(?:[vV]|go)?(\d+(?:\.\d+)+)")


TOOL_PROBE_TIMEOUT_SECONDS = 3.0

PROBE_REASON_OK = "ok"
PROBE_REASON_MISSING = "missing"
PROBE_REASON_TIMEOUT = "timeout"
PROBE_REASON_ERROR = "error"
PROBE_REASON_EMPTY = "empty"


@dataclass(frozen=True, slots=True)
class ToolProbe:
    """Why a version probe ended the way it did, so checks can say "engine stopped" not "missing"."""

    version: str | None
    reason: str = PROBE_REASON_EMPTY


def probe_tool(
    binary: str, cmd: list[str], *, timeout: float = TOOL_PROBE_TIMEOUT_SECONDS
) -> ToolProbe:
    """Run a version probe with a hard timeout and report the failure mode."""
    resolved = shutil.which(binary)
    if not resolved:
        return ToolProbe(None, PROBE_REASON_MISSING)
    # Ignore the Microsoft Store redirect stub for python
    if binary == "python" and "windowsapps" in resolved.lower():
        return ToolProbe(None, PROBE_REASON_MISSING)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ToolProbe(None, PROBE_REASON_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return ToolProbe(None, PROBE_REASON_ERROR)
    output = (proc.stdout or proc.stderr or "").strip()
    if proc.returncode == 0 and output:
        return ToolProbe(output.splitlines()[0].strip(), PROBE_REASON_OK)
    return ToolProbe(None, PROBE_REASON_ERROR)


def _probe_tool(binary: str, cmd: list[str]) -> str | None:
    return probe_tool(binary, cmd).version


class DevToolsCheck(BaseCheck):
    id = "tools"
    name = "Developer Toolchain"
    category = "toolchain"
    description = "Detect installed CLI tools (git, python, uv, node, rustc, go, docker, winget)."
    order = 30
    expected_versions: dict[str, str] | None = None

    def run(self) -> CheckResult:
        found: list[str] = []
        missing_core: list[str] = []
        mismatches: list[str] = []
        core_tools = {"git", "python", "uv", "node"}

        for name, cmd in TOOL_SPECS:
            version = _probe_tool(name, cmd)
            expected = (self.expected_versions or {}).get(name)
            if version:
                found.append(f"{name}: {version}")
            elif name in core_tools:
                missing_core.append(name)
            if expected:
                match = _TOOL_VERSION.search(version or "")
                actual = match.group(1) if match else ""
                if not (actual == expected or actual.startswith(f"{expected}.")):
                    mismatches.append(f"{name}: expected {expected}, found {actual or 'no version'}")

        if not found:
            return CheckResult(
                check_id=self.id,
                name=self.name,
                category=self.category,
                status=Status.FAIL,
                summary="No standard developer tools found in PATH",
                fix_hint="Install tools via `winget install Git.Git astral-sh.uv OpenJS.NodeJS.LTS`.",
            )

        status = Status.OK if not missing_core else Status.INFO
        summary = f"{len(found)}/{len(TOOL_SPECS)} tools detected"
        if missing_core:
            summary += f" (not in PATH: {', '.join(missing_core)})"
        if mismatches:
            status = Status.WARN
            summary += f". Version expectations unmet: {len(mismatches)}"

        return CheckResult(
            check_id=self.id,
            name=self.name,
            category=self.category,
            status=status,
            summary=summary,
            details=found + mismatches,
        )
