"""The Capability interface every generator implements. See docs/TECHNICAL.md for the design."""
from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import Any

from acuity.schema import KnobDef, TaskSpec


class Capability(ABC):
    name: str = ""
    title: str = ""
    real_world: str = ""  # why this matters in production
    width: int = 640
    height: int = 480

    @abstractmethod
    def knobs(self) -> dict[str, KnobDef]:
        """Difficulty axes. Each level index 0..n-1, higher is harder."""

    @abstractmethod
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        """Sample scene data for these knob levels. MUST fill spec.answer via self.answer(spec)."""

    @abstractmethod
    def answer(self, spec: TaskSpec) -> Any:
        """Ground truth from the spec alone, in plain Python. Never looks at pixels or DOM."""

    @abstractmethod
    def render_body(self, spec: TaskSpec) -> str:
        """HTML/SVG body for the spec. Theme comes from CSS variables (--bg, --fg, --muted, ...)."""

    @abstractmethod
    def rederive(self, dom: dict[str, Any]) -> Any:
        """Independent solver: compute the answer from the rendered DOM (geometry, colour, text)
        WITHOUT reading spec.data. Must not share code paths with answer()."""

    @abstractmethod
    def legibility(self, spec: TaskSpec, dom: dict[str, Any]) -> list[str]:
        """Return a list of floor violations (empty = legible to a person)."""

    def ambiguity(self, spec: TaskSpec, rederived: Any) -> str | None:
        """Return a reason if the answer is not separated from the nearest wrong answer, else None."""
        return None

    def full_levels(self, sweep: str | None = None, level: int = 0) -> dict[str, int]:
        """Base levels for every knob, with `sweep` set to `level` (one knob at a time)."""
        out = {k: d.base_level for k, d in self.knobs().items()}
        if sweep is not None:
            out[sweep] = level
        return out

    def blind_guess_prompt(self, spec: TaskSpec) -> str:
        return spec.question
