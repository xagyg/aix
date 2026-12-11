# AIX - Artificial Intelligence uniX

A governance runtime for self-modifying AI agents, built on the
[Invariant-Bounded Agent Alignment Model (IBAAM)](https://doi.org/10.2139/ssrn.6888518).

The model is the CPU for intent: it thinks, plans and proposes, but never touches the world directly. A small
trusted kernel checks every proposed action and every self-modification against explicit invariants before it can
take effect, and logs the decision. The layering copies Unix; the difference is that the most capable component is
also the least trusted, and is expected to drift.

What works today: give a model (local on Ollama by default, or Claude) a task from the AIX shell, and every action it proposes goes through the kernel
(schema check, pre-execution check, a person's approval where the policy asks for one, the tool, post-execution
check, audit log). The adaptive store, drift measurement and agent versioning are still stubs.

## Architecture

```
 L7  agents        Userland: task agents, defined by invariants and version lineage
 L6  shell         Intent interface: jobs, and where escalations land for a person
 L5  adaptive      Prompts, memory, strategies (allowed to change); advisor hook
 L4  model         Model runtime: proposes, holds no credentials
 ─── L3 syscalls ─ boundary: typed, schema-checked proposals ──────────────────
 L2  kernel        Invariant enforcer: control operator, policy, audit log
 L1  drivers       Tools and sandboxes: hold the credentials
     observability Event-sourced record of every layer (starts as the audit log)
```

| Package | Layer | IBAAM role | State |
|---|---|---|---|
| `aix.agents` | L7 Userland | composition | `Agent`: the loop (model proposes, kernel decides, tool runs, outcome checked) |
| `aix.shell` | L6 Shell | interface | The `aix` command line: tasks, approval prompts, audit view |
| `aix.adaptive` | L5 Adaptive | adaptive | No-op advisor hook (proceed, revise, escalate) |
| `aix.model` | L4 Model runtime | execution (inference) | `Model` protocol, `OllamaModel` (default), `ClaudeModel`, `ScriptedModel` (tests) |
| `aix.syscalls` | L3 Syscall layer | boundary | `Proposal`, the syscall set, schema check |
| `aix.kernel` | L2 Kernel | control | Gatekeeper, declarative policy, hash-chained audit log, quorum gate |
| `aix.drivers` | L1 Drivers | execution (action) | Sandbox files, web fetch, shell |
| `aix.observability` | plane | observability | Re-exports the audit log |
| `aix._vendor.invariant_agent` | | | InvariantAgent2 (Python port), vendored |

The kernel follows IBAAM's control model: two checkpoints (pre-execution on the proposal, post-execution on the
outcome, and only passing outcomes may update adaptive state), three results (pass, transform, reject with block,
escalate or fallback) and three regimes (uncontrolled, advisory, enforced; new invariants start advisory).

Invariants are data. The default set is [`src/aix/policy/default.v1.toml`](src/aix/policy/default.v1.toml); every
decision records the policy version and digest, and agents have no syscall that can write it.

## v1 scope

- A runtime on an existing OS, not a real OS.
- Python throughout; the kernel moves to Rust once its interfaces settle.
- Plain enforcement: conflicts and irreversible actions escalate to a person. HIG-C conflict resolution is v2.
- No functional conscience; the advisor hook is a no-op.
- Policy changes need a human quorum.

## Quick start

Python 3.11 or later. The kernel has no dependencies; the Ollama driver uses only the standard library; Claude needs the `anthropic` package (the `claude` extra).

Windows (PowerShell):

```powershell
cd E:\dev\aix
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[claude,test]"
python -m pytest
```

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. Next time, only the `cd` and activate lines are needed.
macOS or Linux: the same, with `source .venv/bin/activate`.

### The model

By default AIX runs on a local model through [Ollama](https://ollama.com), so nothing leaves your machine and no key
is needed. Install Ollama, then pull a model that supports tool calling:

```powershell
ollama pull qwen3-coder
```

`qwen3-coder` (30B, about 18 GB) is the default. It runs fine on a CPU with enough RAM, but a task can take a minute
or two. For something quicker and weaker, try `--model qwen3.5:2b`. Ollama must be running (it starts with Windows
after install); set `OLLAMA_HOST` if it is not on `http://localhost:11434`.

### Claude (optional)

To use Claude instead, add `--provider claude`. It needs credentials: either sign in with `ant auth login` (the Anthropic CLI; a Claude Console account, separate from claude.ai), or
set an API key from the Claude Console for the session:

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
```

The key is read by the Anthropic SDK only. It never reaches the tools, the kernel or the audit log.

## Running a task

The default model is `qwen3-coder` on Ollama. `ollama list` shows the models you have pulled.

```powershell
python -m aix                                             # qwen3-coder on Ollama (the default)
python -m aix --model qwen3.5:2b                          # any Ollama model you've pulled
python -m aix --provider claude                           # Claude Opus 5.5, needs ant auth login or ANTHROPIC_API_KEY
python -m aix --provider claude --model claude-sonnet-5-5 # a cheaper Claude model
```

This opens the AIX shell. Type a task in plain words, for example:

```text
aix> Fetch https://example.com and save a one-paragraph summary to notes/example.md
```

You see each action the agent proposes and what the kernel decided. When an action needs approval (every shell
command, by default), AIX stops and shows you the command and the agent's reason:

```text
  ESCALATION  shell needs your approval (safety.shell-needs-human)
    arguments: {"command": "dir"}
    agent says: I'll list the folder to see what's there.
    approve? [y/N]
```

The agent remembers the conversation, so you can answer its questions. Shell commands: `:audit [N]` shows the
last N audit records, `:reset` starts a new conversation, `:help`, `:quit`.

Other commands:

```powershell
python -m aix run "TASK"       # one task, then exit
python -m aix audit -n 50      # the audit log
python -m aix demo             # offline kernel demo, no model or key needed
```

Options (before the command): `--sandbox DIR` (default `.\sandbox`), `--audit FILE` (default `.\data\audit.jsonl`),
`--policy FILE`, `--provider` (`ollama`, the default, or `claude`), `--model` (default `qwen3-coder` on Ollama,
`claude-opus-5-5` on Claude, where `claude-sonnet-5-5` is cheaper), `--effort` (Claude only, default `high`),
`--max-steps` (default 25).

### Tools

| Tool | What it does | Default policy |
|---|---|---|
| `list_files`, `read_file`, `write_file` | Files inside the sandbox folder; paths that leave it are refused | Allowed |
| `delete_file` | Deletes a file or an empty folder inside the sandbox | Needs your approval (can't be undone) |
| `web_fetch` | GET an http(s) URL, returns the page text | Allowed |
| `shell` | Runs a command with the sandbox as its working folder | Needs your approval |

AIX detects the operating system and shell at startup (`cmd.exe` on Windows, `/bin/sh` elsewhere), shows them in
the shell's banner and tells the model, so it writes commands for the right shell.

The shell is **not** isolated: an approved command runs as you, with your permissions, and can reach outside the
sandbox. That is why it always asks. To change what needs approval, copy
[`src/aix/policy/default.v1.toml`](src/aix/policy/default.v1.toml), edit it and pass `--policy`.

The model only sees a tool's output after the post-execution check passes. A blocked or denied action comes back to
the model as a refusal with the invariants that fired, and it is told not to work around them.

## Next steps

1. Adaptive store: versioned `/adapt/agent/<id>/...` namespace, with `mem_commit`, `modify` and `rollback` going
   through the kernel.
2. Replay and drift measurement on the audit log, drawing on the vendored InvariantAgent observability code.
3. Isolated drivers: run shell and code in a container or microVM instead of on the host.
4. Freeze the kernel interface as protobuf, then start the Rust kernel.

## Licence

MIT. The vendored InvariantAgent code is MIT too; see [src/aix/_vendor/README.md](src/aix/_vendor/README.md).

## Citing

If you use AIX in your work, please cite it. [CITATION.cff](CITATION.cff) has the same details.

```bibtex
@software{long_aix_2026,
  author = {Long, Brad},
  title  = {AIX: a governance runtime for self-modifying AI agents},
  year   = {2026},
  note   = {https://github.com/xagyg/aix}
}
```

AIX is built on IBAAM:

```bibtex
@article{long_ibaam_2026,
  author = {Long, Brad},
  title  = {Engineering Stable Behaviour in Self-Modifying LLM Agents},
  year   = {2026},
  doi    = {10.2139/ssrn.6888518},
  url    = {https://doi.org/10.2139/ssrn.6888518}
}
```
