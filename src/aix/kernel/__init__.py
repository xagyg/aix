"""L2 Kernel (IBAAM control layer): invariant enforcer, control operator and audit log.

Nothing here may be modified by agents. This package is the part to be rewritten in Rust once its interfaces
(Proposal in, Verdict out, audit records) have settled.
"""

from .audit import AuditLog, AuditRecord
from .gatekeeper import Decision, Gatekeeper, Outcome, Rejection, Verdict
from .kernel import Kernel, Result
from .meta import MetaInvariantGate, PolicyChange
from .policy import Checkpoint, Effect, Invariant, InvariantClass, Policy, PolicyError, Regime

__all__ = [
    "AuditLog", "AuditRecord", "Checkpoint", "Decision", "Effect", "Gatekeeper", "Invariant", "InvariantClass",
    "Kernel", "MetaInvariantGate", "Outcome", "Policy", "PolicyChange", "PolicyError", "Regime", "Rejection",
    "Result", "Verdict",
]
