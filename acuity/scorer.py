"""Strict-but-fair answer parsing and scoring.

Rules (each one is pinned by tests/test_scorer.py):
  1. Prefer a JSON object with an "answer" key, even inside ``` fences or surrounding prose.
  2. Otherwise accept exactly ONE number in the text ("about 42" -> 42, "42 psi" -> 42).
  3. Several different numbers ("B, then C", "40 or 45", "between 40 and 45") -> unparseable -> wrong.
     A hedge never earns credit.
  4. Numbers: correct iff |pred - truth| <= tolerance. Integers: exact match after rounding a .0 float.
"""
from __future__ import annotations

import json
import re
from typing import Any

from acuity.schema import TaskSpec

_NUM = re.compile(r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w])")
_JSON = re.compile(r"\{[^{}]*\"answer\"[^{}]*\}", re.S)


def _to_num(x: Any) -> float | None:
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        nums = _NUM.findall(x)
        uniq = {float(n.replace(",", "")) for n in nums}
        if len(uniq) == 1:
            return uniq.pop()
    return None


def parse(raw: str) -> Any:
    """Return the parsed answer, or None if unparseable."""
    if raw is None:
        return None
    text = raw.strip()
    for m in _JSON.finditer(text):
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        if "answer" in obj:
            v = _to_num(obj["answer"])
            return v if v is not None else (obj["answer"] if isinstance(obj["answer"], str) else None)
    return _to_num(text)


def is_correct(spec: TaskSpec, parsed: Any) -> bool:
    if parsed is None:
        return False
    if spec.answer_type in ("number", "integer"):
        v = _to_num(parsed)
        if v is None:
            return False
        if spec.answer_type == "integer":
            return abs(v - round(v)) < 1e-9 and int(round(v)) == int(spec.answer)
        return abs(v - float(spec.answer)) <= spec.tolerance + 1e-9
    return str(parsed).strip().lower() == str(spec.answer).strip().lower()


def score(spec: TaskSpec, raw: str) -> tuple[Any, bool]:
    p = parse(raw)
    return p, is_correct(spec, p)
