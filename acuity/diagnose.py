"""Name the kind of mistake behind a wrong answer.

A threshold says *where* a model stops seeing; the diagnosis says *how* it fails there. Each wrong answer is
compared with the scene spec (known after the fact, so this is analysis, not grading) and given one plain label,
such as "counted the look-alikes without a leaf" or "read the row below". The report and findings.md group
mistakes by these labels.
"""
from __future__ import annotations

import math
from typing import Any

from acuity.schema import TaskSpec

NO_ANSWER = "gave no usable answer"


def diagnose(spec: TaskSpec, parsed: Any) -> str:
    if parsed is None:
        return NO_ANSWER
    fn = {"gauge": _gauge, "counting": _counting, "arrows": _arrows, "screen_table": _table,
          "screen_state": _state}.get(spec.capability)
    return fn(spec, parsed) if fn else _generic(spec, parsed)


def _generic(spec: TaskSpec, parsed: Any) -> str:
    if isinstance(parsed, (int, float)) and isinstance(spec.answer, (int, float)):
        return "answered too high" if parsed > spec.answer else "answered too low"
    return "picked a wrong option"


def _gauge(spec: TaskSpec, parsed: Any) -> str:
    d = spec.data
    if not isinstance(parsed, (int, float)):
        return NO_ANSWER
    step = (d["vmax"] - d["vmin"]) / d["divisions"]
    off = (parsed - spec.answer) / step
    k = abs(off)
    if abs(k - round(k)) > 0.3:
        return "gave a value between ticks"
    k = round(k)
    if k == 1:
        return "read one minor tick off"
    if k <= 4:
        return "read 2 to 4 minor ticks off"
    per_major = max(1, d["divisions"] // 10)
    if per_major > 1 and k % per_major == 0:
        return "read a whole major tick off"
    return "misread the scale"


def _counting(spec: TaskSpec, parsed: Any) -> str:
    if not isinstance(parsed, (int, float)):
        return NO_ANSWER
    items = spec.data["items"]
    noleaf = sum(1 for i in items if i["kind"] == "noleaf")
    hue = sum(1 for i in items if i["kind"] == "hue")
    t = spec.answer
    if parsed == t + noleaf:
        return "counted the same-colour fruit without a leaf"
    if parsed == t + hue:
        return "counted the look-alike colour"
    if parsed == t + noleaf + hue:
        return "counted every fruit"
    return "over-counted" if parsed > t else "under-counted"


def _cross(p1, p2, q1, q2) -> bool:
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return o(p1, p2, q1) * o(p1, p2, q2) < 0 and o(q1, q2, p1) * o(q1, q2, p2) < 0


def _arrows(spec: TaskSpec, parsed: Any) -> str:
    d = spec.data
    labels = [n["label"] for n in d["nodes"]]
    if parsed not in labels:
        return NO_ANSWER
    i = labels.index(parsed)
    traced = next(e for e in d["edges"] if e["src"] == d["query"])
    if i == d["query"]:
        return "named the box the arrow starts from"
    tp = traced["pts"]
    for e in d["edges"]:
        if e is traced or e["dst"] != i:
            continue
        ep = e["pts"]
        if any(_cross(tp[a], tp[a + 1], ep[b], ep[b + 1]) for a in range(len(tp) - 1) for b in range(len(ep) - 1)):
            return "switched to an arrow that crosses it"
    tx, ty = d["nodes"][traced["dst"]]["x"], d["nodes"][traced["dst"]]["y"]
    near = sorted(range(len(labels)), key=lambda k: math.hypot(d["nodes"][k]["x"] - tx, d["nodes"][k]["y"] - ty))
    if i in near[1:3]:
        return "picked a box next to the right one"
    return "picked an unrelated box"


def _table(spec: TaskSpec, parsed: Any) -> str:
    d = spec.data
    if not isinstance(parsed, (int, float)):
        return NO_ANSWER
    t = d["target"]
    for k, row in enumerate(d["rows"]):
        if abs(row["amount"] - parsed) <= max(spec.tolerance, 0.005) and k != t:
            if abs(k - t) == 1:
                return "read the row above" if k < t else "read the row below"
            return "read the amount of another order"
    return "misread the amount"


def _state(spec: TaskSpec, parsed: Any) -> str:
    bs = spec.data["buttons"]
    names = [b["label"] for b in bs]
    if parsed not in names:
        return "named a button that is not there"
    i = names.index(parsed)
    j = next(k for k, b in enumerate(bs) if b["disabled"])
    if bs[i]["style"] == "ghost":
        return "picked a ghost (borderless) button"
    if abs(i - j) == 1:
        return "picked the button next to the disabled one"
    if bs[i]["style"] == "primary":
        return "picked the highlighted primary button"
    return "picked another enabled button"
