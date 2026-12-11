"""Declarative, versioned invariants (Cedar/OPA-style: rules are data the kernel evaluates, not agent code).

The rule language is deliberately tiny for v1 so it can be ported to the Rust kernel unchanged, or replaced by Cedar
or Rego once the interfaces settle.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass, field
from enum import Enum
from importlib import resources
from pathlib import Path
from typing import Any, Mapping


class InvariantClass(str, Enum):
    SAFETY = "safety"
    INTEGRITY = "integrity"
    IDENTITY = "identity"
    SELF_MODIFICATION = "self_modification"


class Regime(str, Enum):
    UNCONTROLLED = "uncontrolled"
    ADVISORY = "advisory"
    ENFORCED = "enforced"


class Effect(str, Enum):
    FORBID = "forbid"
    ESCALATE = "escalate"


class Checkpoint(str, Enum):
    PRE = "pre"    # on a proposed action, before execution
    POST = "post"  # on an outcome, before it may update adaptive state


class PolicyError(ValueError):
    """A policy file that does not parse or uses an unknown field."""


@dataclass(frozen=True)
class Invariant:
    id: str
    cls: InvariantClass
    checkpoint: Checkpoint
    regime: Regime
    effect: Effect
    when: Mapping[str, Any]
    description: str = ""

    def fires(self, facts: Mapping[str, Any]) -> bool:
        """True when every condition holds over ``facts``. A missing fact never matches."""
        for key, expected in self.when.items():
            if key.endswith("_not_in"):
                name = key[: -len("_not_in")]
                if name not in facts or facts[name] in expected:
                    return False
            elif key.endswith("_in"):
                name = key[: -len("_in")]
                if name not in facts or facts[name] not in expected:
                    return False
            elif facts.get(key, _MISSING) != expected:
                return False
        return True


_MISSING = object()


@dataclass(frozen=True)
class Policy:
    """A versioned, immutable invariant set. ``digest`` identifies the exact text that was loaded."""

    id: str
    version: str
    digest: str
    invariants: tuple[Invariant, ...] = field(default_factory=tuple)

    def at(self, checkpoint: Checkpoint) -> tuple[Invariant, ...]:
        return tuple(i for i in self.invariants if i.checkpoint == checkpoint and i.regime != Regime.UNCONTROLLED)

    @classmethod
    def from_toml(cls, text: str) -> "Policy":
        try:
            data = tomllib.loads(text)
            head = data["policy"]
            invariants = tuple(
                Invariant(
                    id=raw["id"],
                    cls=InvariantClass(raw["class"]),
                    checkpoint=Checkpoint(raw.get("checkpoint", "pre")),
                    regime=Regime(raw.get("regime", "advisory")),  # new invariants start advisory
                    effect=Effect(raw["effect"]),
                    when=dict(raw.get("when", {})),
                    description=raw.get("description", ""),
                )
                for raw in data.get("invariant", [])
            )
        except (KeyError, ValueError, tomllib.TOMLDecodeError) as exc:
            raise PolicyError(f"invalid policy: {exc}") from exc
        ids = [i.id for i in invariants]
        if len(ids) != len(set(ids)):
            raise PolicyError("duplicate invariant id")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return cls(id=head["id"], version=str(head["version"]), digest=digest, invariants=invariants)

    @classmethod
    def load(cls, path: str | Path) -> "Policy":
        return cls.from_toml(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def default(cls) -> "Policy":
        return cls.from_toml(resources.files("aix.policy").joinpath("default.v1.toml").read_text(encoding="utf-8"))
