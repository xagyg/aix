from aix.adaptive import Advice, NoOpAdvisor
from aix.kernel import MetaInvariantGate, PolicyChange
from aix.syscalls import Proposal, Syscall


def test_policy_change_needs_a_human_quorum():
    gate = MetaInvariantGate(frozenset({"brad", "alice", "bob"}), quorum=2)
    change = PolicyChange("old", "new", "tighten payments")
    assert not gate.approves(change, {"brad"})
    assert not gate.approves(change, {"brad", "agent-1"})
    assert gate.approves(change, {"brad", "alice"})


def test_v1_advisor_is_a_no_op():
    p = Proposal(Syscall.ACT, {"tool": "echo"}, "agent-1", 1)
    assert NoOpAdvisor().advise(p) == Advice.PROCEED
