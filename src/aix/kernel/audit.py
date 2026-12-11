"""Append-only, hash-chained audit log: the kernel's record of every decision.

Same idea as InvariantAgent2's JSONL transition store (one JSON object per line, replayable), with a hash chain so
that editing or dropping a past record is detectable. This is the seed of the observability plane.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

GENESIS = "0" * 64


@dataclass(frozen=True)
class AuditRecord:
    seq: int
    ts: str
    kind: str
    data: Mapping[str, Any]
    prev: str
    hash: str

    def to_json(self) -> str:
        return json.dumps(
            {"seq": self.seq, "ts": self.ts, "kind": self.kind, "data": self.data, "prev": self.prev,
             "hash": self.hash},
            sort_keys=True, separators=(",", ":"))


def _digest(seq: int, ts: str, kind: str, data: Mapping[str, Any], prev: str) -> str:
    body = json.dumps({"seq": seq, "ts": ts, "kind": kind, "data": data, "prev": prev},
                      sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class AuditLog:
    """Kernel-owned log. With ``path`` it persists as JSONL; without, it lives in memory (tests, demos)."""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._records: list[AuditRecord] = []
        if self._path is not None and self._path.exists():
            self._records = list(self._read(self._path))
            if not self.verify():
                raise ValueError(f"audit log {self._path} fails hash-chain verification")

    def append(self, kind: str, data: Mapping[str, Any]) -> AuditRecord:
        prev = self._records[-1].hash if self._records else GENESIS
        seq = len(self._records)
        ts = datetime.now(timezone.utc).isoformat()
        data = json.loads(json.dumps(data, default=str))  # freeze to plain JSON
        record = AuditRecord(seq, ts, kind, data, prev, _digest(seq, ts, kind, data, prev))
        self._records.append(record)
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as f:
                f.write(record.to_json() + "\n")
        return record

    def records(self) -> tuple[AuditRecord, ...]:
        return tuple(self._records)

    def verify(self) -> bool:
        prev = GENESIS
        for i, r in enumerate(self._records):
            if r.seq != i or r.prev != prev or r.hash != _digest(r.seq, r.ts, r.kind, r.data, r.prev):
                return False
            prev = r.hash
        return True

    @staticmethod
    def _read(path: Path) -> Iterator[AuditRecord]:
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    o = json.loads(line)
                    yield AuditRecord(o["seq"], o["ts"], o["kind"], o["data"], o["prev"], o["hash"])
