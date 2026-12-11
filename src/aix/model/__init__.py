"""L4 Model runtime (IBAAM execution, inference side): the thinking unit.

A model runs over the task and the adaptive state and emits tool calls, which the agent loop turns into syscall
proposals. It holds no credentials and has no direct effects. Models are swappable: anything that implements
:class:`Model` works, such as :class:`~aix.model.claude.ClaudeModel` or the :class:`ScriptedModel` used in tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call. ``name`` is also the ``tool`` argument of the resulting ``act`` proposal."""

    name: str
    description: str
    input_schema: Mapping[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: Mapping[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class ModelTurn:
    """One model response: some text (its reasoning to show the person, used as the justification), and either
    tool calls to make or ``done``."""

    text: str = ""
    calls: tuple[ToolCall, ...] = ()
    done: bool = False
    stop_reason: str = ""


class Model(Protocol):
    """A conversation with one model about one task. The model keeps its own transcript."""

    def start(self, task: str, tools: Sequence[ToolSpec]) -> ModelTurn: ...

    def reply(self, results: Sequence[ToolResult]) -> ModelTurn: ...

    def follow_up(self, task: str) -> ModelTurn:
        """The person's next message in the same conversation, after an earlier task ended."""
        ...


@dataclass
class ScriptedModel:
    """A model that plays back fixed turns. For tests and offline demos; needs no API key."""

    turns: list[ModelTurn]
    received: list[list[ToolResult]] = field(default_factory=list)
    task: str = ""
    follow_ups: list[str] = field(default_factory=list)

    def start(self, task: str, tools: Sequence[ToolSpec]) -> ModelTurn:
        self.task = task
        return self._next()

    def follow_up(self, task: str) -> ModelTurn:
        self.follow_ups.append(task)
        return self._next()

    def reply(self, results: Sequence[ToolResult]) -> ModelTurn:
        self.received.append(list(results))
        return self._next()

    def _next(self) -> ModelTurn:
        return self.turns.pop(0) if self.turns else ModelTurn(text="(script finished)", done=True)


__all__ = ["Model", "ModelTurn", "ScriptedModel", "ToolCall", "ToolResult", "ToolSpec"]
