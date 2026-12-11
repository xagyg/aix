"""Smoke test: the vendored InvariantAgent2 runtime still runs a governed transition end to end."""

from aix._vendor.invariant_agent import build_agent
from aix._vendor.invariant_agent.core.model.enums import TransitionStatus


def test_vendored_runtime_governs_a_transition():
    agent = build_agent()
    t = agent.run("calc 10+20").transition
    assert t.status == TransitionStatus.Completed
    assert t.outcome.result == "30"
    assert len(agent.transition_store.get_all()) == 1
