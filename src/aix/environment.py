"""The machine AIX runs on: operating system and the shell the ``shell`` tool uses.

Detected once, the first time it is asked for (in practice at startup), and then reused. The model is told this in
its system prompt so it writes commands for the right shell, and the AIX shell shows it in its banner.
"""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass
from functools import cache
from typing import Optional

SHELL_HINTS = {
    "cmd.exe": "use dir, type, copy, move, del; not ls, cat, cp, mv, rm",
    "/bin/sh": "a POSIX shell: ls, cat, cp, mv, rm",
}


@dataclass(frozen=True)
class Environment:
    os_name: str  # such as "Windows 11 (10.0.22000)", "macOS 15.1", "Linux 6.8 (Ubuntu 24.04)"
    machine: str  # such as "AMD64", "arm64"
    shell: str    # what subprocess runs with shell=True: "cmd.exe" or "/bin/sh"

    def summary(self) -> str:
        return f"{self.os_name} on {self.machine}, shell {self.shell}"

    def for_model(self) -> str:
        hint = SHELL_HINTS.get(self.shell, "")
        return (f"Environment: {self.os_name} ({self.machine}). The shell tool runs {self.shell}"
                + (f" ({hint})" if hint else "") + ". For files, use the file tools (list_files, read_file, "
                "write_file, delete_file) rather than the shell.")


def _os_name(system: str) -> str:
    if system == "Windows":
        return f"Windows {platform.release()} ({platform.version()})"
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0] or platform.release()}"
    if system == "Linux":
        try:
            distro = platform.freedesktop_os_release().get("PRETTY_NAME")
        except OSError:
            distro = None
        return f"Linux {platform.release()}" + (f" ({distro})" if distro else "")
    return f"{system} {platform.release()}".strip()


def shell_for(os_kind: str) -> str:
    """The shell ``subprocess.run(..., shell=True)`` uses: ``COMSPEC`` (normally cmd.exe) on Windows, else /bin/sh."""
    if os_kind == "nt":
        return os.path.basename(os.environ.get("COMSPEC", "cmd.exe")).lower()
    return "/bin/sh"


def detect(system: Optional[str] = None, os_kind: Optional[str] = None) -> Environment:
    system = system or platform.system()
    return Environment(_os_name(system), platform.machine() or "unknown", shell_for(os_kind or os.name))


@cache
def current() -> Environment:
    """The environment of this process, detected once."""
    return detect()


__all__ = ["Environment", "current", "detect", "shell_for"]
