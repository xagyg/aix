"""ClaudeModel against a fake client: checks the request shape and the response parsing, no network."""

from types import SimpleNamespace as NS

from aix.model import ToolResult, ToolSpec
from aix.model.claude import ClaudeModel


class FakeClient:
    def __init__(self, responses):
        self.requests = []
        self._responses = list(responses)
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        # copy messages, since the model keeps appending to the same list
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self._responses.pop(0)


def test_tool_call_round_trip():
    tool_use = NS(type="tool_use", id="tu1", name="read_file", input={"path": "a.txt"})
    first = NS(content=[NS(type="text", text="Reading the file."), tool_use], stop_reason="tool_use")
    second = NS(content=[NS(type="text", text="It says hello.")], stop_reason="end_turn")
    client = FakeClient([first, second])
    model = ClaudeModel(client=client)

    turn = model.start("what is in a.txt?", [ToolSpec("read_file", "Read", {"type": "object"})])
    assert turn.text == "Reading the file."
    assert turn.calls[0].name == "read_file" and turn.calls[0].args == {"path": "a.txt"}

    req = client.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["thinking"] == {"type": "adaptive"}
    assert req["output_config"] == {"effort": "high"}
    assert req["fallbacks"] == "default"
    assert req["tools"][0]["name"] == "read_file"

    turn = model.reply([ToolResult("tu1", "hello")])
    assert turn.done and turn.text == "It says hello."
    sent = client.requests[1]["messages"]
    assert sent[1] == {"role": "assistant", "content": first.content}  # content passed back unchanged
    assert sent[2]["content"][0] == {"type": "tool_result", "tool_use_id": "tu1", "content": "hello",
                                     "is_error": False}


def test_refusal_ends_the_task():
    client = FakeClient([NS(content=[], stop_reason="refusal")])
    turn = ClaudeModel(client=client).start("x", [])
    assert turn.done and turn.stop_reason == "refusal"


def test_follow_up_closes_unanswered_tool_use_and_adds_text():
    tool_use = NS(type="tool_use", id="tu1", name="read_file", input={"path": "a.txt"})
    first = NS(content=[tool_use], stop_reason="tool_use")
    second = NS(content=[NS(type="text", text="OK.")], stop_reason="end_turn")
    client = FakeClient([first, second])
    model = ClaudeModel(client=client)
    model.start("task", [ToolSpec("read_file", "Read", {"type": "object"})])
    assert model.follow_up("yes").text == "OK."
    last = client.requests[1]["messages"][-1]
    assert last["role"] == "user"
    assert last["content"][0]["type"] == "tool_result" and last["content"][0]["tool_use_id"] == "tu1"
    assert last["content"][-1] == {"type": "text", "text": "yes"}
