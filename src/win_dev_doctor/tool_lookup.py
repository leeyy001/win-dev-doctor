"""Path handling for tool lookups, including PATH entries that are quoted because they hold spaces."""

from __future__ import annotations

import os
import shutil
import sys


def split_path_entries(raw: str, sep: str | None = None) -> list[str]:
    """Split a PATH string into entries: blanks dropped, surrounding quotes and padding removed.

    A folder with spaces stays one entry, whether it was stored as
    ``C:\\Program Files\\Git\\cmd`` or as the quoted ``"C:\\Program Files\\Git\\cmd"``.
    """
    separator = os.pathsep if sep is None else sep
    entries: list[str] = []
    for part in raw.split(separator):
        entry = part.strip().strip('"').strip()
        if entry:
            entries.append(entry)
    return entries


def _is_executable(path: str) -> bool:
    if not os.path.isfile(path):
        return False
    if sys.platform == "win32":
        return True
    return os.access(path, os.X_OK)


def _candidates(name: str) -> list[str]:
    if sys.platform != "win32" or os.path.splitext(name)[1]:
        return [name]
    extensions = [ext for ext in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if ext]
    return [name + ext.lower() for ext in extensions]


def search_directories(env: dict[str, str] | None = None) -> list[str]:
    """Return the PATH folders usable for lookups: unquoted and with `%VARS%` expanded."""
    source = os.environ if env is None else env
    return [os.path.expandvars(entry) for entry in split_path_entries(source.get("PATH", ""))]


def which_tool(name: str, env: dict[str, str] | None = None) -> str | None:
    """Find an executable like `shutil.which`, but tolerant of quoted PATH folders.

    `shutil.which` (and `CreateProcess`) do not match a directory that is still
    wrapped in quotes, so a tool installed under `C:\\Program Files\\...` looks
    missing whenever the stored PATH entry kept its quotes. This resolver reads
    the PATH itself, entry by entry, and only falls back to the stdlib.
    """
    if not name:
        return None
    if os.path.dirname(name):
        expanded = os.path.expandvars(name)
        return expanded if _is_executable(expanded) else None
    for directory in search_directories(env):
        for candidate in _candidates(name):
            path = os.path.join(directory, candidate)
            if _is_executable(path):
                return path
    return shutil.which(name)


def normalize_process_path(env: dict[str, str] | None = None) -> list[str]:
    """Strip redundant quotes from this process's PATH and report the entries that changed.

    Windows accepts ``"C:\\Program Files\\X"`` as a stored PATH entry, but tool
    lookup and `CreateProcess` only match the unquoted folder, so the tool looks
    missing. Only the in-memory copy is tidied — the registry value is never
    touched — and nothing happens when no entry is quoted.
    """
    target = os.environ if env is None else env
    raw = target.get("PATH", "")
    if '"' not in raw:
        return []
    changed = [part for part in raw.split(os.pathsep) if part != part.strip().strip('"').strip()]
    target["PATH"] = os.pathsep.join(split_path_entries(raw))
    return changed
