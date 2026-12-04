"""Shared task schema. Every capability, gate, model adapter and report speaks these types.

Contract (see CLAUDE.md):
  * A TaskSpec is pure data, produced from a seeded RNG. It holds the scene data and the knob levels.
  * The answer is computed from the spec in plain Python BEFORE any image exists. No model writes answers.
  * A Task is a spec that has been rendered and has passed (or failed) the 6 gates.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

AnswerType = Literal["number", "integer", "choice", "text"]


@dataclass
class KnobDef:
    """One difficulty axis. Levels are integers 0..n_levels-1; higher is harder."""

    name: str
    description: str
    values: list[Any]  # physical value at each level index, e.g. tick spacing in px
    unit: str = ""
    base_level: int = 0  # level used while another knob is being swept

    @property
    def n_levels(self) -> int:
        return len(self.values)

    def value(self, level: int) -> Any:
        return self.values[max(0, min(level, self.n_levels - 1))]


@dataclass
class TaskSpec:
    capability: str
    seed: int
    knobs: dict[str, int]  # knob name -> level index
    data: dict[str, Any]  # scene data (needle value, items, ...)
    question: str
    answer_type: AnswerType
    answer: Any
    tolerance: float = 0.0  # |pred - answer| <= tolerance counts as correct (numbers)
    theme: str = "light"

    @property
    def spec_id(self) -> str:
        payload = json.dumps(
            {"c": self.capability, "s": self.seed, "k": self.knobs, "d": self.data, "t": self.theme},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["spec_id"] = self.spec_id
        return d


@dataclass
class GateResult:
    gate: str
    passed: bool
    detail: str = ""


@dataclass
class Task:
    spec: TaskSpec
    image_path: str = ""
    image_sha256: str = ""
    phash: str = ""
    rederived_answer: Any = None
    gates: list[GateResult] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return bool(self.gates) and all(g.passed for g in self.gates)

    @property
    def task_id(self) -> str:
        return self.spec.spec_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "spec": self.spec.to_dict(),
            "image_path": self.image_path,
            "image_sha256": self.image_sha256,
            "phash": self.phash,
            "rederived_answer": self.rederived_answer,
            "gates": [asdict(g) for g in self.gates],
            "accepted": self.accepted,
        }


@dataclass
class Trial:
    """One staircase step: a model answering one accepted task."""

    model: str
    capability: str
    knob: str
    level: int
    task_id: str
    raw_response: str
    parsed: Any
    correct: bool
    image_path: str = ""
    truth: Any = None
