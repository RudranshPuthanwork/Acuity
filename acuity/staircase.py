"""Adaptive staircase threshold search, borrowed from human psychophysics (eye tests).

For one (model, capability, knob): start easy, step harder after a correct answer and easier after a wrong
one (1-up/1-down, which converges on the 50%-correct level). Big steps until the first reversal, then single
steps. Stop after `reversals` reversals (and at least `min_trials`) or `max_trials`
trials. Every trial uses a FRESH validated task at
the current level. Then fit a logistic psychometric curve by maximum likelihood; its 50% point is the
model's breaking point ('threshold') for that knob, with a bootstrap confidence interval.
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import numpy as np

from acuity.schema import Trial


@dataclass
class StaircaseResult:
    model: str
    capability: str
    knob: str
    n_levels: int
    trials: list[Trial] = field(default_factory=list)
    reversals: int = 0
    threshold: float | None = None  # in level units; None = no breaking point inside the legible range
    ci: tuple[float, float] | None = None
    slope: float | None = None
    status: str = ""  # "converged" | "never_failed" | "never_passed" | "max_trials"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["trials"] = [asdict(t) for t in self.trials]
        return d


def fit_logistic(levels: list[float], correct: list[bool], n_levels: int) -> tuple[float, float]:
    """MLE of p(correct | x) = 1 / (1 + exp((x - t) / s)) on a grid. Returns (t, s)."""
    x = np.asarray(levels, dtype=float)
    y = np.asarray(correct, dtype=float)
    ts = np.arange(-1.0, n_levels + 0.01, 0.05)
    ss = np.array([0.25, 0.4, 0.6, 0.8, 1.0, 1.4, 2.0, 3.0])
    T, S = np.meshgrid(ts, ss, indexing="ij")
    z = (x[None, None, :] - T[..., None]) / S[..., None]
    p = 1.0 / (1.0 + np.exp(np.clip(z, -50, 50)))
    p = np.clip(p, 0.01, 0.99)  # lapse/guess floor keeps the fit robust to one odd answer
    ll = (y * np.log(p) + (1 - y) * np.log(1 - p)).sum(-1)
    i, j = np.unravel_index(np.argmax(ll), ll.shape)
    return float(ts[i]), float(ss[j])


def bootstrap_ci(levels: list[float], correct: list[bool], n_levels: int, n: int = 200, seed: int = 0
                 ) -> tuple[float, float]:
    rng = random.Random(seed)
    idx = list(range(len(levels)))
    ts = []
    for _ in range(n):
        b = [rng.choice(idx) for _ in idx]
        t, _ = fit_logistic([levels[k] for k in b], [correct[k] for k in b], n_levels)
        ts.append(t)
    ts.sort()
    return ts[int(0.05 * n)], ts[int(0.95 * n) - 1]


def run_staircase(
    model_name: str,
    capability: str,
    knob: str,
    n_levels: int,
    trial_fn: Callable[[int, int], Trial | None],
    max_trials: int = 30,
    reversals: int = 8,
    start_level: int = 0,
    seed: int = 0,
    min_trials: int = 20,
) -> StaircaseResult:
    """trial_fn(level, visit_index) -> Trial (or None if no valid task could be built at that level)."""
    res = StaircaseResult(model_name, capability, knob, n_levels)
    level, step, last_dir = start_level, 2, 0
    visits: dict[int, int] = {}
    misses = 0
    while len(res.trials) < max_trials and (res.reversals < reversals or len(res.trials) < min_trials):
        v = visits.get(level, 0)
        visits[level] = v + 1
        t = trial_fn(level, v)
        if t is None:  # nothing legible/valid at this level: treat the level as out of range
            misses += 1
            if misses > 5:
                break
            level = max(0, level - 1)
            continue
        res.trials.append(t)
        direction = 1 if t.correct else -1
        if last_dir and direction != last_dir:
            res.reversals += 1
            step = 1
        last_dir = direction
        level = max(0, min(n_levels - 1, level + direction * step))

    xs = [t.level for t in res.trials]
    ys = [t.correct for t in res.trials]
    if not res.trials:
        res.status = "no_valid_tasks"
        return res
    if all(ys):
        res.status = "never_failed"
    elif not any(ys):
        res.status = "never_passed"
    else:
        res.status = "converged" if res.reversals >= reversals else "max_trials"
    t, s = fit_logistic(xs, ys, n_levels)
    res.slope = s
    if res.status in ("converged", "max_trials") and -0.5 <= t <= n_levels - 0.5:
        res.threshold = round(t, 3)
        lo, hi = bootstrap_ci(xs, ys, n_levels, seed=seed)
        res.ci = (round(lo, 3), round(hi, 3))
    return res


def level_to_value(values: list[Any], level: float) -> float | None:
    """Interpolate a fractional level onto the knob's physical scale."""
    if level is None:
        return None
    nums = [float(v) for v in values]
    if level <= 0:
        return nums[0]
    if level >= len(nums) - 1:
        return nums[-1]
    lo = int(math.floor(level))
    f = level - lo
    return nums[lo] + f * (nums[lo + 1] - nums[lo])
