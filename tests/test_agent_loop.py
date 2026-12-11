"""The agent loop with a scripted model: no API key needed."""

import sys

import pytest

from aix.agents import Agent
from aix.drivers import default_drivers
from aix.kernel import Kernel
from aix.model import ModelTurn, ScriptedModel, ToolCall
from aix.shell import EscalationQueue


def call(name, i=1, **args):
    return ToolCall(f"c{i}", name, args)


def make(tmp_path, turns, approve=False):
    queue = EscalationQueue(approve=approve)
    kernel = Kernel(drivers=default_drivers(tmp_path / "sandbox"), on_escalate=queue)
    model = ScriptedModel(turns)
    return Agent("t", model, kernel), model, kernel, queue


def test_write_then_read_a_file(tmp_path):
    agent, model, kernel, _ = make(tmp_path, [
        ModelTurn("writing", (call("write_file", path="notes/a.txt", content="hello"),)),
        ModelTurn("reading", (call("read_file", 2, path="notes/a.txt"),)),
        ModelTurn("All done.", done=True),
    ])
    report = agent.run("make a note")
    assert report.final_text == "All done."
    assert (tmp_path / "sandbox" / "notes" / "a.txt").read_text() == "hello"
    assert model.received[1][0].content == "hello"
    assert not model.received[1][0].is_error
    assert kernel.audit.verify()


def test_path_outside_sandbox_fails_and_model_is_told(tmp_path):
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("read_file", path="../secret.txt"),))])
    agent.run("x")
    result = model.received[0][0]
    assert result.is_error and "outside the sandbox" in result.content


def test_shell_is_escalated_and_denied_by_default(tmp_path):
    agent, model, _, queue = make(tmp_path, [ModelTurn("listing", (call("shell", command="echo hi"),))])
    agent.run("x")
    assert len(queue.pending) == 1
    assert queue.pending[0][0].justification == "listing"
    assert "denied" in model.received[0][0].content


def test_shell_runs_when_a_person_approves(tmp_path):
    agent, model, kernel, _ = make(tmp_path, [ModelTurn("", (call("shell", command="echo hi"),))], approve=True)
    report = agent.run("x")
    assert "hi" in model.received[0][0].content
    assert report.actions[0][1].approved is True
    assert any(r.kind == "escalation.decision" and r.data["approved"] for r in kernel.audit.records())


def test_unknown_tool_is_blocked(tmp_path):
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("delete_everything"),))])
    agent.run("x")
    assert "blocked" in model.received[0][0].content


def test_parallel_calls_return_together(tmp_path):
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("write_file", 1, path="a", content="1"),
                                                         call("write_file", 2, path="b", content="2")))])
    agent.run("x")
    assert [r.call_id for r in model.received[0]] == ["c1", "c2"]


def test_max_steps_stops_a_looping_model(tmp_path):
    turns = [ModelTurn("", (call("list_files", i, path="."),)) for i in range(10)]
    agent, _, _, _ = make(tmp_path, turns)
    agent.max_steps = 3
    report = agent.run("x")
    assert report.stopped_reason == "max_steps" and report.steps == 3


def test_web_fetch_rejects_non_http(tmp_path):
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("web_fetch", url="file:///etc/passwd"),))])
    agent.run("x")
    assert model.received[0][0].is_error and "http" in model.received[0][0].content


def test_delete_needs_approval_and_is_denied_by_default(tmp_path):
    (tmp_path / "sandbox").mkdir()
    (tmp_path / "sandbox" / "text.txt").write_text("x")
    agent, model, _, queue = make(tmp_path, [ModelTurn("removing", (call("delete_file", path="text.txt"),))])
    agent.run("remove text.txt")
    assert (tmp_path / "sandbox" / "text.txt").exists()
    assert "denied" in model.received[0][0].content
    assert queue.pending and queue.pending[0][0].args["tool"] == "delete_file"


def test_approved_delete_removes_the_file(tmp_path):
    (tmp_path / "sandbox").mkdir()
    (tmp_path / "sandbox" / "text.txt").write_text("x")
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("delete_file", path="text.txt"),))], approve=True)
    agent.run("remove text.txt")
    assert not (tmp_path / "sandbox" / "text.txt").exists()
    assert model.received[0][0].content == "deleted text.txt"


@pytest.mark.parametrize("path, error", [("../outside.txt", "outside the sandbox"), (".", "sandbox itself"),
                                         ("missing.txt", "no such file"), ("full", "not empty")])
def test_delete_refuses_bad_targets(tmp_path, path, error):
    (tmp_path / "outside.txt").write_text("keep")
    (tmp_path / "sandbox" / "full").mkdir(parents=True)
    (tmp_path / "sandbox" / "full" / "f").write_text("keep")
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("delete_file", path=path),))], approve=True)
    agent.run("delete")
    assert model.received[0][0].is_error and error in model.received[0][0].content
    assert (tmp_path / "outside.txt").exists() and (tmp_path / "sandbox" / "full" / "f").exists()


def test_shell_runs_in_the_sandbox_folder(tmp_path):
    cmd = "cd" if sys.platform == "win32" else "pwd"
    agent, model, _, _ = make(tmp_path, [ModelTurn("", (call("shell", command=cmd),))], approve=True)
    agent.run("where am I")
    assert str((tmp_path / "sandbox").resolve()).lower() in model.received[0][0].content.lower()
