"""File drivers confined to one sandbox folder. A path that resolves outside it is refused."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from ..model import ToolSpec

MAX_READ = 200_000  # characters


class SandboxError(PermissionError):
    pass


class _Sandboxed:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def path(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and not p.is_relative_to(self.root):
            raise SandboxError(f"path is outside the sandbox: {rel}")
        return p


class ListFilesDriver(_Sandboxed):
    spec = ToolSpec("list_files", "List files and folders under a folder in the sandbox ('.' for the top).",
                    {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]})

    def call(self, args: Mapping[str, Any]) -> Any:
        p = self.path(str(args.get("path", ".")))
        if not p.is_dir():
            raise FileNotFoundError(f"not a folder: {args.get('path')}")
        entries = sorted(p.rglob("*"))[:500]
        return "\n".join(str(e.relative_to(self.root)).replace("\\", "/") + ("/" if e.is_dir() else "")
                         for e in entries) or "(empty)"


class ReadFileDriver(_Sandboxed):
    spec = ToolSpec("read_file", "Read a UTF-8 text file in the sandbox.",
                    {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]})

    def call(self, args: Mapping[str, Any]) -> Any:
        text = self.path(str(args["path"])).read_text(encoding="utf-8", errors="replace")
        return text if len(text) <= MAX_READ else text[:MAX_READ] + "\n[truncated]"


class WriteFileDriver(_Sandboxed):
    spec = ToolSpec("write_file", "Create or overwrite a UTF-8 text file in the sandbox.",
                    {"type": "object",
                     "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                     "required": ["path", "content"]})

    def call(self, args: Mapping[str, Any]) -> Any:
        p = self.path(str(args["path"]))
        p.parent.mkdir(parents=True, exist_ok=True)
        content = str(args["content"])
        p.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} characters to {args['path']}"


class DeleteFileDriver(_Sandboxed):
    spec = ToolSpec("delete_file", "Delete a file, or an empty folder, in the sandbox. Cannot be undone, so a person "
                    "approves each delete.",
                    {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]})

    def call(self, args: Mapping[str, Any]) -> Any:
        p = self.path(str(args["path"]))
        if p == self.root:
            raise SandboxError("cannot delete the sandbox itself")
        if p.is_dir():
            if any(p.iterdir()):
                raise IsADirectoryError(f"folder is not empty: {args['path']}")
            p.rmdir()
        elif p.exists():
            p.unlink()
        else:
            raise FileNotFoundError(f"no such file: {args['path']}")
        return f"deleted {args['path']}"
