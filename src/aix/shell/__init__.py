"""L6 Shell (intent interface): turns a human request into a job, and is where escalations land.

v1 escalates every irreversible or unsandboxed action to a person. :class:`EscalationQueue` records escalations
without approving them (for tests and unattended runs); the CLI in :mod:`aix.shell.cli` asks the person.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..kernel.gatekeeper import Verdict
from ..syscalls import Proposal


@dataclass(frozen=True)
class Job:
    """The Intent API: goal, constraints, budget, escalation rules, deadline."""

    goal: str
    constraints: tuple[str, ...] = ()
    budget: float | None = None
    escalate_to: str = ""
    deadline: str | None = None


@dataclass
class EscalationQueue:
    """Records each escalation and approves according to ``approve`` (deny by default)."""

    approve: bool = False
    pending: list[tuple[Proposal, Verdict]] = field(default_factory=list)

    def __call__(self, proposal: Proposal, verdict: Verdict) -> bool:
        self.pending.append((proposal, verdict))
        return self.approve


__all__ = ["EscalationQueue", "Job"]
