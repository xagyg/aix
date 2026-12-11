"""Observability plane: the event-sourced record of every layer.

v1 starts from the kernel's hash-chained audit log. Replay, tracing and drift measurement (behavioural: violation
and escalation rates, scenario-suite pass rate) come next; the vendored InvariantAgent observability module is the
reference for drift and stability.
"""

from ..kernel.audit import AuditLog, AuditRecord

__all__ = ["AuditLog", "AuditRecord"]
