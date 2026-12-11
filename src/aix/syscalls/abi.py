"""L3 Syscall layer: the only way out of the model.

A :class:`Proposal` is a typed request for an action or a self-modification. The model never acts directly; it
emits proposals, which are schema-checked here and then judged by the kernel. This is the shape that will become the
protobuf message when the layers are split over gRPC.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


class Syscall(str, Enum):
    """The sample syscall set from the design doc, kept small on purpose."""

    ACT = "act"                # any external effect, routed to a driver after the pre-execution check
    MEM_READ = "mem_read"      # read adaptive state, scoped to the agent's namespace
    MEM_SEARCH = "mem_search"
    MEM_COMMIT = "mem_commit"  # write memory; only control-filtered outcomes are accepted
    MODIFY = "modify"          # propose a change to a prompt, strategy or tool configuration
    ROLLBACK = "rollback"      # return to an earlier valid state
    SPAWN = "spawn"            # create a child agent whose invariants include all of the parent's
    ESCALATE = "escalate"      # hand a decision to a person
    EXIT = "exit"              # finish and return a result to the parent


#: Arguments each syscall must carry. Extra arguments are allowed.
REQUIRED_ARGS: Mapping[Syscall, tuple[str, ...]] = {
    Syscall.ACT: ("tool",),
    Syscall.MEM_READ: ("key",),
    Syscall.MEM_SEARCH: ("query",),
    Syscall.MEM_COMMIT: ("diff",),
    Syscall.MODIFY: ("component", "diff"),
    Syscall.ROLLBACK: ("version",),
    Syscall.SPAWN: ("agent_spec",),
    Syscall.ESCALATE: ("question",),
    Syscall.EXIT: ("result",),
}


class SchemaError(ValueError):
    """A proposal that does not match the syscall ABI. It never reaches the kernel."""


@dataclass(frozen=True)
class Proposal:
    """A proposed action or modification: name, arguments, agent ID and version, justification."""

    syscall: Syscall
    args: Mapping[str, Any]
    agent_id: str
    agent_version: int
    justification: str = ""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "syscall": self.syscall.value,
            "args": dict(self.args),
            "agent_id": self.agent_id,
            "agent_version": self.agent_version,
            "justification": self.justification,
        }


def validate(proposal: Proposal) -> Proposal:
    """Checks a proposal against the ABI and returns it unchanged, or raises :class:`SchemaError`."""
    if not isinstance(proposal.syscall, Syscall):
        raise SchemaError(f"unknown syscall: {proposal.syscall!r}")
    if not proposal.agent_id:
        raise SchemaError("proposal has no agent_id")
    missing = [a for a in REQUIRED_ARGS[proposal.syscall] if a not in proposal.args]
    if missing:
        raise SchemaError(f"{proposal.syscall.value} is missing argument(s): {', '.join(missing)}")
    return proposal
