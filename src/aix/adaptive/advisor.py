"""Advisor hook: proposal in; proceed, revise or escalate out.

A no-op in v1. In v2 a functional conscience plugs in here. It weighs what the agent *should* do, so it may drift;
only the kernel decides what it *may* do, so the advisor can never turn a kernel rejection into a pass.
"""

from __future__ import annotations

from enum import Enum
from typing import Protocol

from ..syscalls import Proposal


class Advice(str, Enum):
    PROCEED = "proceed"
    REVISE = "revise"
    ESCALATE = "escalate"


class Advisor(Protocol):
    def advise(self, proposal: Proposal) -> Advice: ...


class NoOpAdvisor:
    def advise(self, proposal: Proposal) -> Advice:
        return Advice.PROCEED
