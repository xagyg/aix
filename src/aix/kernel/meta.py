"""Meta-invariants: who may change the invariants.

Changing the policy is like replacing the kernel. It needs a human quorum (for example two of three named people);
no agent, including a governance agent, can approve one. v1 counts named approvals; signed changes come later.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PolicyChange:
    from_digest: str
    to_digest: str
    reason: str


class MetaInvariantGate:
    def __init__(self, authorities: frozenset[str], quorum: int) -> None:
        if not 0 < quorum <= len(authorities):
            raise ValueError("quorum must be between 1 and the number of authorities")
        self.authorities = authorities
        self.quorum = quorum

    def approves(self, change: PolicyChange, approvers: set[str]) -> bool:
        """True when at least ``quorum`` distinct named authorities approved. Unknown names do not count."""
        return len(approvers & self.authorities) >= self.quorum
