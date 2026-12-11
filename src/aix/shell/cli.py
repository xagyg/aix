"""The AIX command line.

    python -m aix                      interactive shell: type tasks, approve escalations, view the audit log
    python -m aix run "TASK"           run one task and exit
    python -m aix audit [-n N]         show the last N audit records
    python -m aix demo                 the offline kernel demo (no model, no API key)

The model runs locally on Ollama by default (qwen3-coder). Use --provider claude for Claude, --model to pick another.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable, Optional, Sequence

from ..agents import Agent, RunReport
from ..drivers import default_drivers
from ..environment import current as current_environment
from ..kernel import AuditLog, Kernel, Policy, Verdict
from ..model import Model, ToolCall
from ..syscalls import Proposal

DEFAULT_AUDIT = Path("data") / "audit.jsonl"
DEFAULT_SANDBOX = Path("sandbox")


def _short(value: object, limit: int = 300) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\r", "")
    return text if len(text) <= limit else text[:limit] + "..."


def make_prompt_approver(ask: Callable[[str], str] = input, out=print) -> Callable[[Proposal, Verdict], bool]:
    """Asks the person at the terminal to approve or deny each escalated proposal."""

    def approve(proposal: Proposal, verdict: Verdict) -> bool:
        args = {k: v for k, v in proposal.args.items() if k != "tool"}
        out("")
        out(f"  ESCALATION  {proposal.args.get('tool')} needs your approval ({', '.join(verdict.fired)})")
        out(f"    arguments: {_short(args, 800)}")
        if proposal.justification:
            out(f"    agent says: {_short(proposal.justification, 800)}")
        while True:
            answer = ask("    approve? [y/N] ").strip().lower()
            if answer in ("y", "yes"):
                return True
            if answer in ("", "n", "no"):
                return False

    return approve


def make_observer(out=print):
    def observe(kind: str, data: object) -> None:
        if kind == "model":
            out(f"\n{data}")
        elif kind == "proposal":
            call: ToolCall = data  # type: ignore[assignment]
            out(f"  -> {call.name} {_short(dict(call.args), 200)}")
        elif kind == "verdict":
            _, result = data  # type: ignore[misc]
            if result.outcome is None:
                state = "denied" if result.approved is False else f"blocked ({', '.join(result.pre.fired)})"
            elif result.committable:
                state = "ok" + (" (approved)" if result.approved else "")
            else:
                state = "failed"
            out(f"     {state}")
        elif kind == "done":
            report: RunReport = data  # type: ignore[assignment]
            out(f"\n[{report.steps} step(s), {report.stopped_reason}]")

    return observe


def print_audit(log: AuditLog, n: int, out=print) -> None:
    records = log.records()[-n:] if n > 0 else log.records()
    for r in records:
        d = r.data
        if r.kind.startswith("check."):
            p = d["proposal"]
            what = p["args"].get("tool") or p["args"].get("component") or ""
            detail = f"{p['syscall']}({what}) -> {d['decision']}" + (f"/{d['rejection']}" if d["rejection"] else "")
            if d["fired"]:
                detail += f" fired={d['fired']}"
        else:
            detail = _short(d, 160)
        out(f"{r.seq:>5}  {r.ts[:19]}  {r.kind:<20} {detail}")
    out(f"({len(log.records())} records, hash chain {'ok' if log.verify() else 'BROKEN'})")


PROVIDERS = ("ollama", "claude")
DEFAULT_MODELS = {"ollama": "qwen3-coder", "claude": "claude-opus-5-5"}


def build_model(provider: str, name: Optional[str], effort: str) -> Model:
    if provider == "claude":
        from ..model.claude import DEFAULT_MODEL, ClaudeModel

        return ClaudeModel(model=name or DEFAULT_MODEL, effort=effort)
    from ..model.ollama import DEFAULT_MODEL as OLLAMA_DEFAULT, OllamaModel

    return OllamaModel(model=name or OLLAMA_DEFAULT)


def run_task(task: str, kernel: Kernel, model: Model, max_steps: int, out=print,
             follow_up: bool = False) -> RunReport:
    agent = Agent("cli-agent", model, kernel, max_steps=max_steps, observer=make_observer(out))
    return agent.run(task, follow_up=follow_up)


def _kernel(args, approver) -> Kernel:
    policy = Policy.load(args.policy) if args.policy else Policy.default()
    return Kernel(policy=policy, audit=AuditLog(args.audit), drivers=default_drivers(args.sandbox),
                  on_escalate=approver)


def _explain(exc: Exception) -> str:
    text = f"error: {type(exc).__name__}: {exc}"
    if "auth" in type(exc).__name__.lower() or "api_key" in str(exc) or "credentials" in str(exc).lower():
        text += "\nClaude credentials missing or invalid: run `ant auth login`, or set ANTHROPIC_API_KEY."
    return text


def interactive(args, model_factory: Callable[[], Model], ask=input, out=print) -> None:
    kernel = _kernel(args, make_prompt_approver(ask, out))
    provider = getattr(args, "provider", "ollama")
    out(f"AIX shell. Model: {getattr(args, 'model', None) or DEFAULT_MODELS[provider]} on {provider}")
    out(f"System: {current_environment().summary()}")
    out(f"Sandbox: {Path(args.sandbox).resolve()}  Audit log: {Path(args.audit).resolve()}")
    out("Type a task, or :audit [N], :reset, :help, :quit")
    model: Optional[Model] = None  # one conversation, kept across tasks until :reset
    while True:
        try:
            line = ask("\naix> ").strip()
        except (EOFError, KeyboardInterrupt):
            out("")
            return
        if not line:
            continue
        if line in (":q", ":quit", ":exit"):
            return
        if line == ":help":
            out("Type a task in plain words. Shell commands and irreversible actions ask for your approval.\n"
                "The agent remembers the conversation, so you can answer its questions or follow up.\n"
                ":audit [N]  show the last N audit records (default 20)\n"
                ":reset      start a new conversation\n:quit      leave")
            continue
        if line == ":reset":
            model = None
            out("Started a new conversation.")
            continue
        if line.startswith(":audit"):
            parts = line.split()
            print_audit(kernel.audit, int(parts[1]) if len(parts) > 1 else 20, out)
            continue
        follow_up = model is not None
        try:
            if model is None:
                model = model_factory()
            run_task(line, kernel, model, args.max_steps, out, follow_up=follow_up)
        except KeyboardInterrupt:
            out("\n[interrupted]")
            model = None  # the transcript may be half-written; start a new conversation
        except Exception as exc:  # keep the shell alive on API or network errors
            out("\n" + _explain(exc))
            model = None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="aix", description="AIX governance runtime")
    parser.add_argument("--sandbox", default=str(DEFAULT_SANDBOX), help="folder the agent's tools work in")
    parser.add_argument("--audit", default=str(DEFAULT_AUDIT), help="audit log file (JSONL)")
    parser.add_argument("--policy", default=None, help="policy file (default: the built-in v1 policy)")
    parser.add_argument("--provider", default="ollama", choices=PROVIDERS,
                        help="where the model runs: ollama (local, the default) or claude (Anthropic API)")
    parser.add_argument("--model", default=None,
                        help="model name (default: qwen3-coder for ollama, claude-opus-5-5 for claude)")
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"],
                        help="Claude only: how much effort the model spends")
    parser.add_argument("--max-steps", type=int, default=25, help="most model turns with tool calls per task")
    sub = parser.add_subparsers(dest="command")
    run_p = sub.add_parser("run", help="run one task")
    run_p.add_argument("task")
    audit_p = sub.add_parser("audit", help="show the audit log")
    audit_p.add_argument("-n", type=int, default=20, help="records to show (0 for all)")
    sub.add_parser("demo", help="offline kernel demo")
    args = parser.parse_args(argv)

    if args.command == "demo":
        from ..demo import main as demo_main

        demo_main()
        return 0
    if args.command == "audit":
        path = Path(args.audit)
        if not path.exists():
            print(f"no audit log at {path.resolve()}")
            return 1
        print_audit(AuditLog(path), args.n)
        return 0
    factory = lambda: build_model(args.provider, args.model, args.effort)  # noqa: E731
    if args.command == "run":
        kernel = _kernel(args, make_prompt_approver())
        try:
            report = run_task(args.task, kernel, factory(), args.max_steps)
        except Exception as exc:
            print(_explain(exc))
            return 2
        return 0 if report.stopped_reason != "max_steps" else 1
    interactive(args, factory)
    return 0


if __name__ == "__main__":
    sys.exit(main())
