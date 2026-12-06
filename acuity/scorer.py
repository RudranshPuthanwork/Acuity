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


def parse_choice(raw: str, options: list[str]) -> str | None:
    """Choice answers (box labels, button names). JSON {"answer": "<label>"} first; otherwise exactly ONE
    option named in the text. Matching is case-insensitive and whole-word; naming two options is a hedge."""
    if raw is None:
        return None
    text = raw.strip()
    norm = {o.strip().lower(): o for o in options}
    for m in _JSON.finditer(text):
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        if "answer" in obj and isinstance(obj["answer"], str):
            return norm.get(obj["answer"].strip().strip('"\'.').lower())
    # longest options first so "Archive all" wins over "Archive"
    found = []
    rest = text.lower()
    for o in sorted(norm, key=len, reverse=True):
        pat = r"(?<![\w-])" + re.escape(o) + r"(?![\w-])"
        if re.search(pat, rest):
            found.append(norm[o])
            rest = re.sub(pat, " ", rest)
    return found[0] if len(found) == 1 else None


def score(spec: TaskSpec, raw: str) -> tuple[Any, bool]:
    if spec.answer_type == "choice":
        p = parse_choice(raw, spec.data.get("options", []))
        return p, p is not None and p == spec.answer
    p = parse(raw)
    return p, is_correct(spec, p)
