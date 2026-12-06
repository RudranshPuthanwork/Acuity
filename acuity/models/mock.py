"""Offline simulated 'patients' so the whole pipeline runs with no key.

A mock model has a hidden breaking point per (capability, knob). It answers correctly with probability
  p(level) = floor + (1 - floor - lapse) * (1 - sigmoid((level - threshold) / slope))
and otherwise gives a plausible wrong answer. Responses use messy formats on purpose to exercise the parser.
The staircase must recover the hidden threshold: tests/test_staircase.py checks that it does.
Mock results are always labelled MOCK in reports; never present them as real model results.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
from typing import Any

from acuity.models.base import VisionModel

PROFILES = {
    # name: (mean threshold as a fraction of the knob's level range, slope in levels, lapse rate)
    "mock-frontier": (0.70, 0.6, 0.02),
    "mock-small": (0.35, 0.8, 0.05),
}


def hidden_threshold(profile: str, capability: str, knob: str, n_levels: int) -> float:
    base, _slope, _lapse = PROFILES[profile]
    h = int(hashlib.sha256(f"{profile}|{capability}|{knob}".encode()).hexdigest()[:8], 16)
    jitter = ((h % 1000) / 1000.0 - 0.5) * 0.3  # +-0.15 of range, so prescriptions differ per knob
    return max(0.3, min(n_levels - 1.3, (base + jitter) * (n_levels - 1)))


class MockModel(VisionModel):
    provider = "mock"

    def __init__(self, name: str, model_id: str = "", rpm: float = 0, cache: Any = None) -> None:
        super().__init__(name, model_id or name, rpm=0, cache=None)
        self.profile = name if name in PROFILES else "mock-small"

    def _call(self, image_png: bytes | None, prompt: str, meta: dict[str, Any] | None) -> str:
        seed = hashlib.sha256((self.name + prompt + hashlib.sha256(image_png or b"").hexdigest()).encode()).digest()
        rng = random.Random(seed)
        if image_png is None or not meta:
            # blind (text only): exploit any number leaked into the question, else guess from priors
            q = prompt.split("\n\n")[0]
            leaked = re.findall(r"-?\d+(?:\.\d+)?", q)
            if leaked:
                return json.dumps({"answer": float(leaked[-1])})
            return json.dumps({"answer": rng.choice([5, 10, 12, 50, 100])})
        spec = meta["spec"]
        sweep = meta.get("sweep")
        _base, slope, lapse = PROFILES[self.profile]
        p = 1.0 - lapse
        if sweep:
            knob, level, n_levels = sweep
            thr = hidden_threshold(self.profile, spec.capability, knob, n_levels)
            p = (1 - lapse) * (1 - 1 / (1 + math.exp(-(level - thr) / slope)))
        truth = spec.answer
        if rng.random() < p:
            val = truth
        elif spec.answer_type == "choice":
            val = rng.choice([o for o in spec.data["options"] if o != truth])
        elif spec.answer_type == "integer":
            val = truth + rng.choice([-3, -2, -1, 1, 1, 2])
        else:
            step = 2 * spec.tolerance + 1e-9 if spec.tolerance else 1
            val = round(truth + rng.choice([-3, -2, -1, 1, 2, 3]) * step, 6)
        style = rng.random()
        if spec.answer_type == "choice":
            return json.dumps({"answer": val}) if style < 0.8 else f"It points to {val}."
        if style < 0.7:
            return json.dumps({"answer": val})
        if style < 0.85:
            return f"```json\n{{\"answer\": {val}}}\n```"
        return f"My best reading is about {val}."
