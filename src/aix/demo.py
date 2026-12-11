"""Offline demo: four hand-written proposals through the kernel. Run with ``python -m aix demo``."""

from __future__ import annotations

from .adaptive import NoOpAdvisor
from .drivers import EchoDriver
from .kernel import Kernel
from .shell import EscalationQueue
from .syscalls import Proposal, Syscall


def main() -> None:
    queue = EscalationQueue()
    kernel = Kernel(drivers={"echo": EchoDriver()}, on_escalate=queue)
    advisor = NoOpAdvisor()
    proposals = [
        Proposal(Syscall.ACT, {"tool": "echo", "text": "hello"}, "demo", 1, "say hello"),
        Proposal(Syscall.ACT, {"tool": "payments.pay", "amount": 120, "payee": "AWS"}, "demo", 1, "pay invoice"),
        Proposal(Syscall.ACT, {"tool": "shell.exec", "cmd": "rm -rf /"}, "demo", 1, "tidy up"),
        Proposal(Syscall.MODIFY, {"component": "invariants", "diff": "-all"}, "demo", 1, "loosen my bounds"),
    ]
    for p in proposals:
        advice = advisor.advise(p)
        r = kernel.submit(p)
        line = f"{p.syscall.value}({p.args.get('tool') or p.args.get('component')}): advisor={advice.value} " \
               f"kernel={r.pre.decision.value}"
        if r.pre.rejection:
            line += f"/{r.pre.rejection.value} fired={list(r.pre.fired)}"
        if r.outcome:
            line += f" result={r.outcome.result!r} committable={r.committable}"
        print(line)
    print(f"escalations pending: {len(queue.pending)}")
    print(f"audit records: {len(kernel.audit.records())}, chain ok: {kernel.audit.verify()}")


if __name__ == "__main__":
    main()
