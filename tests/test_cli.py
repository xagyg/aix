"""The interactive shell, driven by scripted input and a scripted model."""

from types import SimpleNamespace as NS

from aix.model import ModelTurn, ScriptedModel, ToolCall
from aix.shell import cli


def test_interactive_task_with_approval_and_audit(tmp_path):
    args = NS(sandbox=str(tmp_path / "sb"), audit=str(tmp_path / "audit.jsonl"), policy=None, max_steps=5)
    inputs = iter(["say hi", "y", ":audit 0", ":quit"])
    lines = []
    model = ScriptedModel([
        ModelTurn("I'll run echo.", (ToolCall("c1", "shell", {"command": "echo hi"}),)),
        ModelTurn("Done: it printed hi.", done=True),
    ])
    cli.interactive(args, lambda: model, ask=lambda prompt: next(inputs), out=lines.append)
    text = "\n".join(lines)
    assert "ESCALATION  shell needs your approval" in text
    assert "ok (approved)" in text
    assert "Done: it printed hi." in text
    assert "escalation.decision" in text and "hash chain ok" in text
    assert "hi" in model.received[0][0].content


def test_audit_command_reads_the_log(tmp_path, capsys):
    from aix.kernel import AuditLog

    path = tmp_path / "audit.jsonl"
    AuditLog(path).append("task.start", {"task": "x"})
    assert cli.main(["--audit", str(path), "audit"]) == 0
    assert "task.start" in capsys.readouterr().out


def test_conversation_is_kept_across_tasks_until_reset(tmp_path):
    args = NS(sandbox=str(tmp_path / "sb"), audit=str(tmp_path / "audit.jsonl"), policy=None, max_steps=5)
    inputs = iter(["list files", "yes", ":reset", "hello", ":quit"])
    made = []

    def factory():
        made.append(ScriptedModel([ModelTurn("Shall I look inside?", done=True), ModelTurn("Looking.", done=True)]))
        return made[-1]

    lines = []
    cli.interactive(args, factory, ask=lambda prompt: next(inputs), out=lines.append)
    assert len(made) == 2  # one conversation, then a new one after :reset
    assert made[0].task == "list files" and made[0].follow_ups == ["yes"]
    assert made[1].task == "hello" and made[1].follow_ups == []
    assert "Started a new conversation." in lines
