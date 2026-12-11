# Vendored code

## invariant_agent

A copy of the Python port of InvariantAgent2 (IA2), the IBAAM reference implementation. It is copied in, not
linked, so AIX can change it freely.

- Source: `E:\dev\invariant-agent-py`, `src/invariant_agent`, commit `d818dff1c1ed4aab6a9a2acf87db7c319ac36179`
  (version 0.1.0). That package is itself a line-for-line port of the C# InvariantAgent2 at
  https://github.com/xagyg/InvariantAgent2.
- Licence: MIT, see `invariant_agent/LICENSE`.
- Changes: none. `__pycache__` was left out.

Import it as `aix._vendor.invariant_agent`; the package uses relative imports, so it works at this path.

### What AIX takes from it

| IA2 piece | AIX use |
|---|---|
| `core/control/evaluator.py`, `safety.py` (gatekeeper: invariants checked at plan, execution, self-modification and reduction) | Reference for `aix.kernel.gatekeeper`. Its evaluator does HIG-C conflict resolution, which AIX defers to v2, so the v1 kernel uses plain enforcement with the same pre/post checkpoints. |
| `storage.py` (JSONL transition store), `core/replay.py` | Reference for `aix.kernel.audit` (JSONL, now hash-chained) and for replay in the observability plane. |
| `observability.py`, `core/drift.py` | Drift and stability measurement for the observability plane. |
| `conscience/`, `core/conscience.py` | Not used in v1. Candidate implementation for the v2 advisor hook in `aix.adaptive`. |
