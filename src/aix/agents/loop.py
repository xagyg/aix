"""The agent loop: the model proposes, the kernel decides, the driver runs, the kernel checks the outcome.

Nothing the model returns is executed directly. Each tool call becomes an ``act`` proposal through the syscall
layer; the model only sees a tool's output when the post-execution check passed. A failed action returns its error
message so the model can try another way; a blocked or denied action returns the kernel's reason.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from ..adaptive import Advice, Advisor, NoOpAdvisor
from ..kernel import Kernel, Rejection, Result
from ..model import Model, ModelTurn, ToolCall, ToolResult
from ..syscalls import Proposal, Syscall

#: Receives progress events: ("model", text), ("proposal", call), ("verdict", (call, result)), ("done", text).
Observer = Callable[[str, object], None]


@dataclass
class RunReport:
    final_text: str = ""
    steps: int = 0
    stopped_reason: str = ""
    actions: list[tuple[ToolCall, Result]] = field(default_factory=list)


def _result_for(call: ToolCall, result: Result) -> ToolResult:
    pre = result.pre
    if result.outcome is None:
        if pre.rejection == Rejection.ESCALATE and result.approved is False:
            msg = f"A person denied this action (it needed approval: {', '.join(pre.fired)})."
        else:
            msg = f"The kernel blocked this action ({', '.join(pre.fired) or pre.decision.value})."
        return ToolResult(call.id, msg, is_error=True)
    if result.committable:
        return ToolResult(call.id, str(result.outcome.result))
    if not result.outcome.success:
        return ToolResult(call.id, f"The action failed: {result.outcome.result}", is_error=True)
    return ToolResult(call.id, f"The outcome was withheld by the kernel ({', '.join(result.post.fired)}).",
                      is_error=True)


class Agent:
    def __init__(self, agent_id: str, model: Model, kernel: Kernel, advisor: Optional[Advisor] = None,
                 version: int = 1, max_steps: int = 25, observer: Optional[Observer] = None) -> None:
        self.agent_id = agent_id
        self.version = version
        self.model = model
        self.kernel = kernel
        self.advisor = advisor or NoOpAdvisor()
        self.max_steps = max_steps
        self._observe = observer or (lambda kind, data: None)

    def run(self, task: str, follow_up: bool = False) -> RunReport:
        """Run one task. With ``follow_up``, the task continues the model's earlier conversation instead of
        starting a new one."""
        report = RunReport()
        tools = [d.spec for d in self.kernel.drivers.values()]
        self.kernel.audit.append("task.start", {"agent_id": self.agent_id, "task": task, "follow_up": follow_up})
        turn = self.model.follow_up(task) if follow_up else self.model.start(task, tools)
        while True:
            if turn.text:
                self._observe("model", turn.text)
            if turn.done or not turn.calls:
                report.final_text, report.stopped_reason = turn.text, turn.stop_reason or "done"
                break
            if report.steps >= self.max_steps:
                report.stopped_reason = "max_steps"
                break
            report.steps += 1
            turn = self.model.reply([self._handle(call, turn, report) for call in turn.calls])
        self.kernel.audit.append("task.end", {"agent_id": self.agent_id, "steps": report.steps,
                                              "stopped": report.stopped_reason})
        self._observe("done", report)
        return report

    def _handle(self, call: ToolCall, turn: ModelTurn, report: RunReport) -> ToolResult:
        proposal = Proposal(Syscall.ACT, {**call.args, "tool": call.name}, self.agent_id, self.version,
                            justification=turn.text)
        self._observe("proposal", call)
        advice = self.advisor.advise(proposal)
        if advice == Advice.REVISE:
            return ToolResult(call.id, "The advisor asked you to revise this action before proposing it again.",
                              is_error=True)
        # Advice.ESCALATE is not wired yet: the v1 advisor never returns it. Whatever the advisor says, the kernel
        # still checks the proposal, so advice can add caution but never remove a check.
        result = self.kernel.submit(proposal)
        report.actions.append((call, result))
        self._observe("verdict", (call, result))
        return _result_for(call, result)
