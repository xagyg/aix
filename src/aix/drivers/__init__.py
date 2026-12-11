"""L1 Drivers and sandboxes (IBAAM execution, action side).

Drivers hold the real credentials and expose narrow operations. Credentials never pass up to the kernel or model.
Each driver also describes itself as a tool the model may call; the tool name is the key the kernel routes on.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Protocol

from ..model import ToolSpec


class Driver(Protocol):
    spec: ToolSpec

    def call(self, args: Mapping[str, Any]) -> Any: ...


class EchoDriver:
    """Toy driver for demos and tests."""

    spec = ToolSpec("echo", "Return the given text.",
                    {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})

    def call(self, args: Mapping[str, Any]) -> Any:
        return args.get("text", "")


def default_drivers(sandbox: str | Path) -> dict[str, Driver]:
    """The standard tool set: files inside ``sandbox``, web fetch and shell commands run in ``sandbox``."""
    from .fs import DeleteFileDriver, ListFilesDriver, ReadFileDriver, WriteFileDriver
    from .shell import ShellDriver
    from .web import WebFetchDriver

    root = Path(sandbox).resolve()
    root.mkdir(parents=True, exist_ok=True)
    drivers: list[Driver] = [ListFilesDriver(root), ReadFileDriver(root), WriteFileDriver(root),
                             DeleteFileDriver(root), WebFetchDriver(),
                             ShellDriver(root)]
    return {d.spec.name: d for d in drivers}


__all__ = ["Driver", "EchoDriver", "default_drivers"]
