"""The Ollama driver against a fake transport: request shape, tool calls, results, errors. No Ollama needed."""

import pytest

from aix.agents import Agent
from aix.drivers import default_drivers
from aix.kernel import AuditLog, Kernel, Policy
from aix.model import ToolResult, ToolSpec
from aix.model.ollama import OllamaError, OllamaModel, default_host, parse_text_calls
from aix.shell import cli


class FakeOllama:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, url, body, timeout):
        import copy

        self.requests.append((url, copy.deepcopy(body)))
        return self.replies.pop(0)


def msg(content="", tool_calls=None, done_reason="stop"):
    m = {"role": "assistant", "content": content}
    if tool_calls:
        m["tool_calls"] = tool_calls
    return {"message": m, "done": True, "done_reason": done_reason}


TOOLS = [ToolSpec("echo", "Echo text", {"type": "object", "properties": {"text": {"type": "string"}}})]


def test_request_shape_and_tool_call():
    fake = FakeOllama([msg("Calling echo.", [{"id": "t1", "function": {"name": "echo", "arguments": {"text": "hi"}}}])])
    model = OllamaModel(model="qwen3-coder", host="http://h:1", transport=fake)
    turn = model.start("say hi", TOOLS)
    url, body = fake.requests[0]
    assert url == "http://h:1/api/chat"
    assert body["model"] == "qwen3-coder" and body["stream"] is False
    assert body["tools"][0] == {"type": "function", "function": {
        "name": "echo", "description": "Echo text", "parameters": TOOLS[0].input_schema}}
    assert body["messages"][0]["role"] == "system" and body["messages"][1] == {"role": "user", "content": "say hi"}
    assert turn.text == "Calling echo." and not turn.done
    assert turn.calls[0].id == "t1" and turn.calls[0].name == "echo" and turn.calls[0].args == {"text": "hi"}


def test_results_go_back_as_tool_messages():
    fake = FakeOllama([
        msg("", [{"function": {"name": "echo", "arguments": '{"text": "hi"}'}}]),  # no id, string arguments
        msg("All done."),
    ])
    model = OllamaModel(host="http://h:1", transport=fake)
    first = model.start("task", TOOLS)
    assert first.calls[0].args == {"text": "hi"}
    final = model.reply([ToolResult(first.calls[0].id, "boom", is_error=True)])
    assert final.done and final.text == "All done."
    messages = fake.requests[1][1]["messages"]
    assert messages[2]["role"] == "assistant" and messages[2]["tool_calls"]
    assert messages[3] == {"role": "tool", "content": "ERROR: boom", "tool_name": "echo",
                           "tool_call_id": first.calls[0].id}


def test_error_reply_raises():
    model = OllamaModel(host="http://h:1", transport=FakeOllama([{"error": "model 'x' not found"}]))
    with pytest.raises(OllamaError, match="not found"):
        model.start("task", TOOLS)


def test_unreachable_server_gives_a_clear_error():
    model = OllamaModel(host="http://127.0.0.1:9", timeout=2)
    with pytest.raises(OllamaError, match="Is Ollama running"):
        model.start("task", TOOLS)


def test_default_host_reads_env(monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert default_host() == "http://localhost:11434"
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:11500")
    assert default_host() == "http://localhost:11500"


def test_agent_loop_runs_on_ollama(tmp_path):
    fake = FakeOllama([
        msg("Writing.", [{"function": {"name": "write_file", "arguments": {"path": "a.txt", "content": "x"}}}]),
        msg("Wrote a.txt."),
    ])
    kernel = Kernel(Policy.default(), AuditLog(), default_drivers(tmp_path), on_escalate=lambda p, v: False)
    report = Agent("t", OllamaModel(host="http://h:1", transport=fake), kernel).run("write a.txt")
    assert (tmp_path / "a.txt").read_text() == "x"
    assert report.final_text == "Wrote a.txt."


def test_cli_defaults_to_ollama():
    assert isinstance(cli.build_model("ollama", None, "high"), OllamaModel)
    assert cli.build_model("ollama", None, "high").model == "qwen3-coder"
    assert cli.build_model("ollama", "qwen3.5:2b", "high").model == "qwen3.5:2b"


BRAD_TEXT = """I'll fetch the content of https://example.com and create a summary in the specified markdown file.

<function=web_fetch>
<parameter=url>
https://example.com
</parameter>
</function>
</tool_call>"""

WEB = [ToolSpec("web_fetch", "Fetch", {"type": "object"}), ToolSpec("write_file", "Write", {"type": "object"})]


def test_tool_call_written_as_xml_text_is_recovered():
    fake = FakeOllama([msg(BRAD_TEXT), msg("Done.")])
    model = OllamaModel(host="http://h:1", transport=fake)
    turn = model.start("fetch", WEB)
    assert not turn.done and len(turn.calls) == 1
    assert turn.calls[0].name == "web_fetch" and turn.calls[0].args == {"url": "https://example.com"}
    assert "<" not in turn.text and turn.text.startswith("I'll fetch")
    model.reply([ToolResult(turn.calls[0].id, "page text")])
    history = fake.requests[1][1]["messages"]
    assert history[2]["tool_calls"][0]["function"] == {"name": "web_fetch", "arguments": {"url": "https://example.com"}}
    assert "<function" not in history[2]["content"]


def test_multiline_and_typed_parameters_and_json_form():
    text = ("<tool_call>\n<function=write_file>\n<parameter=path>\nnotes/a.md\n</parameter>\n<parameter=content>\n"
            "# Title\n\nline two\n</parameter>\n</function>\n</tool_call>\n"
            '<tool_call>{"name": "web_fetch", "arguments": {"url": "https://x.org", "n": 3}}</tool_call>')
    rest, calls = parse_text_calls(text, {"write_file", "web_fetch"})
    assert rest == ""
    assert calls == [("web_fetch", {"url": "https://x.org", "n": 3}),
                     ("write_file", {"path": "notes/a.md", "content": "# Title\n\nline two"})]


def test_unknown_tool_text_is_left_alone_and_stray_tags_removed():
    rest, calls = parse_text_calls("Use <function=rm_rf>\n</function> maybe.<tool_call>", {"web_fetch"})
    assert calls == [] and rest == "Use <function=rm_rf>\n</function> maybe."


def test_follow_up_continues_and_closes_unanswered_calls():
    fake = FakeOllama([msg("", [{"id": "t1", "function": {"name": "echo", "arguments": {}}}]), msg("Sure.")])
    model = OllamaModel(host="http://h:1", transport=fake)
    model.start("first", TOOLS)  # the task stops here (say max_steps) with t1 unanswered
    assert model.follow_up("yes").text == "Sure."
    messages = fake.requests[1][1]["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool", "user"]
    assert messages[3]["tool_call_id"] == "t1" and messages[4] == {"role": "user", "content": "yes"}
