"""The control operator: evaluates the invariant set over a proposal (pre) or an outcome (post).

Returns pass, transform or reject, with the invariants that fired. v1 uses plain enforcement: any enforced
invariant that fires rejects, forbid blocks, escalate hands the decision to a person, and advisory invariants are
evaluated and logged but never change the result. Conflict resolution between invariants (HIG-C) is v2; it reduces
to this behaviour when there is no conflict, so the interface stays the same.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional

from ..syscalls import Proposal
from .audit import AuditLog
from .policy import Checkpoint, Effect, Policy, Regime


class Decision(str, Enum):
    PASS = "pass"
    TRANSFORM = "transform"  # a safe variant; reserved, no v1 invariant produces it
    REJECT = "reject"


class Rejection(str, Enum):
    BLOCK = "block"
    ESCALATE = "escalate"
    FALLBACK = "fallback"  # reserved for a safe default


@dataclass(frozen=True)
class Outcome:
    """What a driver returned for a proposal that passed the pre-execution check."""

    proposal: Proposal
    success: bool
    result: Any = None


@dataclass(frozen=True)
class Verdict:
    checkpoint: Checkpoint
    decision: Decision
    rejection: Optional[Rejection] = None
    fired: tuple[str, ...] = ()
    advisory: tuple[str, ...] = ()
    policy_version: str = ""
    audit_seq: int = -1
    transformed: Optional[Proposal] = field(default=None)

    @property
    def allowed(self) -> bool:
        return self.decision != Decision.REJECT


def _facts(proposal: Proposal, outcome: Optional[Outcome] = None) -> dict[str, Any]:
    facts: dict[str, Any] = dict(proposal.args)
    facts.update(syscall=proposal.syscall.value, agent_id=proposal.agent_id)
    if outcome is not None:
        facts["success"] = outcome.success
    return facts


class Gatekeeper:
    """Kernel reference monitor. Holds a policy it cannot be asked to change and logs every check."""

    def __init__(self, policy: Policy, audit: AuditLog) -> None:
        self._policy = policy
        self._audit = audit

    @property
    def policy(self) -> Policy:
        return self._policy

    def check(self, proposal: Proposal) -> Verdict:
        """Pre-execution checkpoint."""
        return self._evaluate(Checkpoint.PRE, proposal, _facts(proposal))

    def check_outcome(self, outcome: Outcome) -> Verdict:
        """Post-execution checkpoint: only outcomes that pass may update adaptive state."""
        return self._evaluate(Checkpoint.POST, outcome.proposal, _facts(outcome.proposal, outcome),
                              extra={"success": outcome.success})

    def _evaluate(self, checkpoint: Checkpoint, proposal: Proposal, facts: Mapping[str, Any],
                  extra: Optional[Mapping[str, Any]] = None) -> Verdict:
        fired, advisory, effects = [], [], set()
        for inv in self._policy.at(checkpoint):
            if not inv.fires(facts):
                continue
            if inv.regime == Regime.ADVISORY:
                advisory.append(inv.id)
            else:
                fired.append(inv.id)
                effects.add(inv.effect)

        if Effect.FORBID in effects:
            decision, rejection = Decision.REJECT, Rejection.BLOCK
        elif Effect.ESCALATE in effects:
            decision, rejection = Decision.REJECT, Rejection.ESCALATE
        else:
            decision, rejection = Decision.PASS, None

        record = self._audit.append(f"check.{checkpoint.value}", {
            "proposal": proposal.to_dict(),
            **(extra or {}),
            "decision": decision.value,
            "rejection": rejection.value if rejection else None,
            "fired": fired,
            "advisory": advisory,
            "policy": {"id": self._policy.id, "version": self._policy.version, "digest": self._policy.digest},
        })
        return Verdict(checkpoint, decision, rejection, tuple(fired), tuple(advisory), self._policy.version,
                       record.seq)
