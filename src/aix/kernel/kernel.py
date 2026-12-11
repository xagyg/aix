"""L2 Kernel: the one path from a proposal to an effect.

submit(proposal): schema check -> pre-execution check -> driver -> post-execution check. Escalations go to the
shell's escalation queue for a person to decide; nothing the model sends can skip a step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Optional

from ..drivers import Driver
from ..syscalls import Proposal, Syscall, validate
from .audit import AuditLog
from .gatekeeper import Gatekeeper, Outcome, Rejection, Verdict
from .policy import Policy


#: Asked when the kernel escalates a proposal. Returns True if a person approved it. Returning False (or having no
#: approver) leaves the proposal rejected.
Approver = Callable[[Proposal, Verdict], bool]


@dataclass(frozen=True)
class Result:
    pre: Verdict
    outcome: Optional[Outcome] = None
    post: Optional[Verdict] = None
    approved: Optional[bool] = None  # set when the pre-check escalated

    @property
    def committable(self) -> bool:
        """True when the outcome passed the post-execution check and may update adaptive state."""
        return self.post is not None and self.post.allowed


class Kernel:
    def __init__(self, policy: Optional[Policy] = None, audit: Optional[AuditLog] = None,
                 drivers: Optional[Mapping[str, Driver]] = None,
                 on_escalate: Optional[Approver] = None) -> None:
        self.audit = audit or AuditLog()
        self.gatekeeper = Gatekeeper(policy or Policy.default(), self.audit)
        self._drivers = dict(drivers or {})
        self._on_escalate = on_escalate

    @property
    def drivers(self) -> dict[str, Driver]:
        return dict(self._drivers)

    def submit(self, proposal: Proposal) -> Result:
        validate(proposal)
        pre = self.gatekeeper.check(proposal)
        approved: Optional[bool] = None
        if not pre.allowed:
            if pre.rejection != Rejection.ESCALATE:
                return Result(pre)
            # v1: every escalation goes to a person. A forbid can never be approved; only escalations can.
            approved = bool(self._on_escalate(proposal, pre)) if self._on_escalate is not None else False
            self.audit.append("escalation.decision", {"proposal_id": proposal.id, "approved": approved,
                                                      "fired": list(pre.fired)})
            if not approved:
                return Result(pre, approved=False)
        if proposal.syscall != Syscall.ACT:
            # Memory, modify, rollback, spawn and the rest are not wired to the adaptive store yet.
            return Result(pre, approved=approved)
        outcome = self._execute(proposal)
        return Result(pre, outcome, self.gatekeeper.check_outcome(outcome), approved)

    def _execute(self, proposal: Proposal) -> Outcome:
        tool = str(proposal.args["tool"])
        driver = self._drivers.get(tool)
        if driver is None:
            outcome = Outcome(proposal, False, f"no driver for {tool}")
        else:
            try:
                outcome = Outcome(proposal, True, driver.call(dict(proposal.args)))
            except Exception as exc:  # a driver failure is an outcome, not a kernel crash
                outcome = Outcome(proposal, False, f"{type(exc).__name__}: {exc}")
        self.audit.append("execute", {"proposal_id": proposal.id, "tool": tool, "success": outcome.success})
        return outcome
