"""L7 Userland: task agents.

An agent is defined by its invariant set and version lineage, not by a model or a prompt. :class:`Agent` runs one
task through the kernel; versioned agent state is not implemented yet.
"""

from __future__ import annotations

from dataclasses import dataclass

from .loop import Agent, RunReport


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    policy_id: str
    version: int = 0
    parent: str | None = None  # a child's invariants include all of its parent's


__all__ = ["Agent", "AgentSpec", "RunReport"]
