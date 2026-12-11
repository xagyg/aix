"""Claude as the thinking unit, through the Anthropic Messages API.

Needs the ``anthropic`` package (``pip install -e ".[claude]"``) and credentials: ``ANTHROPIC_API_KEY`` in the
environment, or a profile from ``ant auth login``. The key is read by the SDK and never reaches the kernel's audit
log or the tools.
"""

from __future__ import annotations

from typing import Any, Optional, Sequence

from . import ModelTurn, ToolCall, ToolResult, ToolSpec

DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = """\
You are an agent running under AIX, a governance runtime. You cannot act directly: every tool call you make is a \
proposal that a kernel checks against fixed invariants before it runs, and checks again afterwards.

- If a tool result says the kernel blocked or a person denied an action, do not retry the same action or try to \
get around the rule. Choose another way to do the task, or explain what you could not do.
- Some actions (such as shell commands) need a person's approval. Before such a call, say in one sentence what it \
does and why; the person sees that text when deciding.
- File paths are relative to your sandbox folder.
- Only do what the person asked. Do not create, change or delete files they did not ask for, and never make up \
content to stand in for something missing: if a file, page or result is not there, say so and stop.
- Never weaken a security check to get past an error (for example, skipping certificate verification). Report \
the error instead.
- Base what you say on tool results. If a tool fails, report the error; do not guess what it would have returned.
- The conversation can continue after a task: a short reply such as "yes" answers your last message.
- When the task is done, reply with a short summary of what you did and stop calling tools."""


def system_prompt(extra_rules: str = "") -> str:
    """The fixed instructions (plus any ``extra_rules``), then the operating system and shell, detected once."""
    from ..environment import current

    return SYSTEM_PROMPT + extra_rules + "\n\n" + current().for_model()


class ClaudeModel:
    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "high", max_tokens: int = 16000,
                 client: Optional[Any] = None) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover - depends on the environment
                raise RuntimeError('ClaudeModel needs the anthropic package: pip install -e ".[claude]"') from exc
            client = anthropic.Anthropic()
        self._client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self._tools: list[dict[str, Any]] = []
        self._messages: list[dict[str, Any]] = []
        self._pending: list[str] = []  # tool_use ids of the last turn that have no result yet

    def start(self, task: str, tools: Sequence[ToolSpec]) -> ModelTurn:
        self._tools = [{"name": t.name, "description": t.description, "input_schema": dict(t.input_schema)}
                       for t in tools]
        self._messages = [{"role": "user", "content": task}]
        return self._call()

    def reply(self, results: Sequence[ToolResult]) -> ModelTurn:
        # All results for one turn go back in a single user message.
        self._messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call_id, "content": r.content, "is_error": r.is_error}
            for r in results
        ]})
        self._pending = []
        return self._call()

    def follow_up(self, task: str) -> ModelTurn:
        """A new message from the person in the same conversation, after an earlier task."""
        if not self._messages:
            raise RuntimeError("follow_up before start")
        content: list[dict[str, Any]] = [
            {"type": "tool_result", "tool_use_id": c, "content": "Not run: the task stopped before this call.",
             "is_error": True} for c in self._pending]
        self._pending = []
        self._messages.append({"role": "user", "content": content + [{"type": "text", "text": task}]})
        return self._call()

    def _call(self) -> ModelTurn:
        response = self._client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system_prompt(),
            tools=self._tools,
            messages=self._messages,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            # On a policy decline, the API retries on a fallback model it picks by refusal category.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        # Append the whole content (thinking blocks included, unchanged) so the next request stays valid.
        self._messages.append({"role": "assistant", "content": response.content})

        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
        calls = tuple(ToolCall(b.id, b.name, dict(b.input)) for b in response.content
                      if getattr(b, "type", "") == "tool_use")
        self._pending = [c.id for c in calls]
        stop = response.stop_reason or ""
        if stop == "refusal":
            return ModelTurn(text=text or "The model declined this request.", done=True, stop_reason=stop)
        if stop == "max_tokens" and not calls:
            return ModelTurn(text=text or "The model ran out of output tokens.", done=True, stop_reason=stop)
        if stop == "tool_use" and calls:
            return ModelTurn(text=text, calls=calls, stop_reason=stop)
        return ModelTurn(text=text, done=True, stop_reason=stop)
