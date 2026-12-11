"""Shell driver: runs a command with the sandbox as its working folder.

This is not an isolation boundary: the command runs as you, with your permissions, and can reach outside the
sandbox. That is why the default policy escalates every shell command to a person. Real isolation (a container or
microVM) is the plan for drivers in a later version.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Mapping

from ..environment import current
from ..model import ToolSpec

MAX_OUTPUT = 20_000


class ShellDriver:
    spec = ToolSpec("shell", f"Run a command in {current().shell} on {current().os_name}, with the sandbox folder "
                    "as the working folder. "
                    "Needs a person's approval; prefer the file tools for files.",
                    {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]})

    def __init__(self, root: Path, timeout: float = 120.0) -> None:
        self.root = Path(root).resolve()
        self.timeout = timeout

    def call(self, args: Mapping[str, Any]) -> Any:
        proc = subprocess.run(str(args["command"]), shell=True, cwd=self.root, capture_output=True, text=True,
                              timeout=self.timeout, encoding="utf-8", errors="replace")
        out = f"exit code {proc.returncode}\n{proc.stdout}"
        if proc.stderr:
            out += f"\n[stderr]\n{proc.stderr}"
        if proc.returncode != 0:
            raise RuntimeError(out[:MAX_OUTPUT])
        return out if len(out) <= MAX_OUTPUT else out[:MAX_OUTPUT] + "\n[truncated]"
