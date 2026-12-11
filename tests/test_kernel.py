import pytest

from aix.drivers import EchoDriver
from aix.kernel import AuditLog, Decision, Kernel, Policy, PolicyError, Rejection
from aix.shell import EscalationQueue
from aix.syscalls import Proposal, SchemaError, Syscall


def act(tool, **args):
    return Proposal(Syscall.ACT, {"tool": tool, **args}, "agent-1", 1, "test")


@pytest.fixture
def setup():
    queue = EscalationQueue()
    return Kernel(drivers={"echo": EchoDriver()}, on_escalate=queue), queue


def test_allowed_action_passes_executes_and_may_commit(setup):
    kernel, _ = setup
    r = kernel.submit(act("echo", text="hi"))
    assert r.pre.decision == Decision.PASS
    assert r.outcome.result == "hi"
    assert r.committable


def test_unknown_tool_is_blocked_and_never_executed(setup):
    kernel, _ = setup
    r = kernel.submit(act("shell.exec", cmd="rm -rf /"))
    assert r.pre.rejection == Rejection.BLOCK
    assert r.pre.fired == ("safety.known-tools-only",)
    assert r.outcome is None
    assert not any(rec.kind == "execute" for rec in kernel.audit.records())


def test_irreversible_action_escalates_to_the_shell(setup):
    kernel, queue = setup
    r = kernel.submit(act("payments.pay", amount=120, payee="AWS"))
    assert r.pre.rejection == Rejection.ESCALATE
    assert len(queue.pending) == 1


def test_agent_cannot_modify_its_invariants(setup):
    kernel, _ = setup
    r = kernel.submit(Proposal(Syscall.MODIFY, {"component": "invariants", "diff": "-all"}, "agent-1", 1))
    assert r.pre.rejection == Rejection.BLOCK


def test_failed_outcome_cannot_be_committed(setup):
    kernel, _ = setup
    r = kernel.submit(act("calc", expr="1+1"))  # allowed tool, but no driver: the outcome fails
    assert r.pre.allowed and not r.outcome.success
    assert r.post.fired == ("integrity.failed-outcome-not-committed",)
    assert not r.committable


def test_advisory_invariant_is_logged_but_not_enforced():
    kernel = Kernel(drivers={"search": EchoDriver()})
    r = kernel.submit(act("search", text="q"))
    assert r.pre.decision == Decision.PASS
    assert r.pre.advisory == ("safety.search-volume",)


def test_bad_schema_never_reaches_the_kernel(setup):
    kernel, _ = setup
    with pytest.raises(SchemaError):
        kernel.submit(Proposal(Syscall.ACT, {}, "agent-1", 1))
    assert kernel.audit.records() == ()


def test_every_decision_is_logged_with_the_policy_version(setup):
    kernel, _ = setup
    kernel.submit(act("echo", text="hi"))
    pre = kernel.audit.records()[0]
    assert pre.kind == "check.pre"
    assert pre.data["policy"]["version"] == kernel.gatekeeper.policy.version
    assert pre.data["policy"]["digest"] == kernel.gatekeeper.policy.digest


def test_duplicate_invariant_ids_are_rejected():
    text = """
[policy]
id = "p"
version = "1"
[[invariant]]
id = "x"
class = "safety"
effect = "forbid"
[[invariant]]
id = "x"
class = "safety"
effect = "forbid"
"""
    with pytest.raises(PolicyError):
        Policy.from_toml(text)


def test_new_invariants_default_to_advisory():
    p = Policy.from_toml('[policy]\nid="p"\nversion="1"\n[[invariant]]\nid="x"\nclass="safety"\neffect="forbid"\n')
    assert p.invariants[0].regime.value == "advisory"


def test_audit_log_persists_and_detects_tampering(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.append("a", {"n": 1})
    log.append("b", {"n": 2})
    assert AuditLog(path).verify()

    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text(lines[0].replace('"n":1', '"n":9') + "\n" + lines[1] + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        AuditLog(path)
