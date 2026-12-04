"""Spec -> answer -> render -> 6 gates. A task ships only if every gate passes; every rejection is logged."""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from acuity import scorer
from acuity.capabilities import Capability
from acuity.render import THEMES, Renderer
from acuity.schema import GateResult, Task, TaskSpec

GATES = ["rederive", "legibility", "unambiguous", "needs_image", "look_invariant", "not_duplicate"]
# look-invariance re-renders in the theme with the opposite background luminance
ALT_THEME = {"light": "dark", "dark": "light", "blueprint": "sepia", "sepia": "blueprint", "industrial": "light"}
DUP_HAMMING = 5  # of 256 dHash bits; closer than this AND same answer = duplicate


def dhash(png: bytes, size: int = 16) -> str:
    img = Image.open(io.BytesIO(png)).convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = np.asarray(img, dtype=np.int16)
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | int(px[r, c] > px[r, c + 1])
    return f"{bits:0{size * size // 4}x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def derive_seed(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _same(cap: Capability, spec: TaskSpec, a: Any, b: Any) -> bool:
    if a is None or b is None:
        return False
    if spec.answer_type == "integer":
        return int(round(float(a))) == int(round(float(b)))
    if spec.answer_type == "number":
        return abs(float(a) - float(b)) <= max(spec.tolerance * 0.5, 1e-6)
    return str(a) == str(b)


@dataclass
class Factory:
    renderer: Renderer
    out_dir: Path
    blind_model: Any  # VisionModel used for gate 4 (text only, no image)
    seen_hashes: dict[str, list[tuple[str, Any]]] = field(default_factory=dict)
    rejections: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.out_dir = Path(self.out_dir)
        (self.out_dir / "images").mkdir(parents=True, exist_ok=True)

    def build(self, cap: Capability, levels: dict[str, int], seed: int, theme: str | None = None,
              spec: TaskSpec | None = None) -> Task:
        rng = random.Random(seed)
        theme = theme or rng.choice(sorted(THEMES))
        if spec is None:
            spec = cap.make_spec(rng, levels, seed, theme)
        task = Task(spec=spec)
        r = self.renderer.render(cap.render_body(spec), spec.theme, cap.width, cap.height)
        task.image_sha256 = r.sha256
        task.phash = dhash(r.png)

        # Gate 1: an independent solver re-derives the answer from the rendered DOM
        red = cap.rederive(r.dom, spec.question)
        task.rederived_answer = red
        ok = _same(cap, spec, red, spec.answer)
        task.gates.append(GateResult("rederive", ok, f"spec={spec.answer} dom={red}"))

        # Gate 2: legibility floors (hard for a model, never unreadable for a person)
        issues = cap.legibility(spec, r.dom)
        task.gates.append(GateResult("legibility", not issues, "; ".join(issues)))

        # Gate 3: unambiguous, the right answer is separated from the nearest wrong one
        amb = cap.ambiguity(spec, red)
        task.gates.append(GateResult("unambiguous", amb is None, amb or ""))

        # Gate 4: needs the image, a text-only model must not get it right from the question alone
        blind_raw = self.blind_model.ask(None, spec.question)
        _, blind_ok = scorer.score(spec, blind_raw)
        task.gates.append(GateResult("needs_image", not blind_ok, f"blind answer={blind_raw.strip()[:60]}"))

        # Gate 5: look-invariant, the same spec in another theme gives the same answer
        alt = ALT_THEME[spec.theme]
        spec_alt = dataclasses.replace(spec, theme=alt)
        r2 = self.renderer.render(cap.render_body(spec_alt), alt, cap.width, cap.height)
        red2 = cap.rederive(r2.dom, spec.question)
        task.gates.append(GateResult("look_invariant", _same(cap, spec, red2, red),
                                     f"{spec.theme}={red} {alt}={red2}"))

        # Gate 6: not a near-duplicate of an accepted task of the same capability
        seen = self.seen_hashes.setdefault(cap.name, [])
        twins = [hamming(task.phash, h) for h, a in seen if str(a) == str(spec.answer)]
        near = min(twins, default=256)
        task.gates.append(GateResult("not_duplicate", near >= DUP_HAMMING,
                                     f"min hamming to a same-answer task={near}"))

        if task.accepted:
            seen.append((task.phash, spec.answer))
            path = self.out_dir / "images" / f"{task.task_id}.png"
            path.write_bytes(r.png)
            task.image_path = str(path.relative_to(self.out_dir))
        else:
            self.rejections.append({"task_id": task.task_id, "capability": cap.name, "knobs": spec.knobs,
                                    "failed": [g.gate for g in task.gates if not g.passed],
                                    "details": {g.gate: g.detail for g in task.gates if not g.passed}})
        task._png = r.png  # type: ignore[attr-defined]  # kept in memory for the evaluator
        return task

    def build_accepted(self, cap: Capability, levels: dict[str, int], seed_parts: tuple, max_tries: int = 12
                       ) -> Task | None:
        """Fresh task at these levels; resample the seed until one passes all gates."""
        for attempt in range(max_tries):
            task = self.build(cap, levels, derive_seed(*seed_parts, attempt))
            if task.accepted:
                return task
        return None

    def write_logs(self) -> None:
        with (self.out_dir / "rejections.jsonl").open("w") as f:
            for rj in self.rejections:
                f.write(json.dumps(rj, sort_keys=True) + "\n")
