"""Re-score a finished run from its saved files and the response cache, with no API key and no re-rendering.

`acuity reproduce` re-renders every image, so it is byte-identical only on the machine (or Docker image) that made
the run: fonts and Chromium builds differ across operating systems. `acuity rescore` checks a run anywhere:

1. every task's answer key is recomputed from its spec by the capability's plain-Python `answer()`;
2. every saved image still matches the hash recorded when it was validated;
3. every model answer is found in `cache/responses.jsonl` under the key built from the model, prompt and image;
4. every answer is parsed and scored again with the scorer;
5. every staircase is refitted (status, 50% point, bootstrap CI) and compared with `thresholds.json`.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from acuity import capabilities, models, scorer
from acuity.models.base import ANSWER_INSTRUCTIONS
from acuity.schema import TaskSpec
from acuity.staircase import bootstrap_ci, fit_logistic

_SPEC_FIELDS = {f.name for f in dataclasses.fields(TaskSpec)}


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b))
    return a == b


def refit(levels: list[int], correct: list[bool], n_levels: int, reversals_needed: int, seed: int) -> dict:
    """The fitting half of `run_staircase`, applied to a saved trial sequence."""
    rev, last = 0, 0
    for ok in correct:
        d = 1 if ok else -1
        if last and d != last:
            rev += 1
        last = d
    if not correct:
        return {"status": "no_valid_tasks", "threshold_level": None, "ci_level": None, "reversals": 0}
    if all(correct):
        status = "never_failed"
    elif not any(correct):
        status = "never_passed"
    else:
        status = "converged" if rev >= reversals_needed else "max_trials"
    t, s = fit_logistic(levels, correct, n_levels)
    out = {"status": status, "threshold_level": None, "ci_level": None, "reversals": rev, "slope": s}
    if status in ("converged", "max_trials") and -0.5 <= t <= n_levels - 0.5:
        out["threshold_level"] = round(t, 3)
        lo, hi = bootstrap_ci(levels, correct, n_levels, seed=seed)
        out["ci_level"] = [round(lo, 3), round(hi, 3)]
    return out


def rescore(out: Path, cache_path: Path = Path("cache/responses.jsonl")) -> dict[str, Any]:
    out = Path(out)
    run = json.loads((out / "run.json").read_text())
    tasks = {}
    for line in (out / "tasks.jsonl").read_text().splitlines():
        if line:
            t = json.loads(line)
            t["image_path"] = t["image_path"].replace("\\", "/")  # runs made on Windows store backslashes
            tasks[t["task_id"]] = t
    trials = [json.loads(line) for line in (out / "trials.jsonl").read_text().splitlines() if line]
    saved = {(r["model"], r["capability"], r["knob"]): r for r in json.loads((out / "thresholds.json").read_text())}
    cache = models.ResponseCache(str(cache_path))
    problems: list[str] = []
    r: dict[str, Any] = {"run": str(out), "mock": bool(run.get("mock"))}

    # 1 + 2: answer keys and images
    keys_ok = imgs_ok = 0
    specs: dict[str, TaskSpec] = {}
    for tid, t in tasks.items():
        spec = TaskSpec(**{k: v for k, v in t["spec"].items() if k in _SPEC_FIELDS})
        specs[tid] = spec
        truth = capabilities.get(spec.capability).answer(spec)
        if _close(truth, spec.answer):
            keys_ok += 1
        else:
            problems.append(f"task {tid}: answer() gives {truth!r}, saved {spec.answer!r}")
        p = out / t["image_path"]
        if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == t["image_sha256"]:
            imgs_ok += 1
        else:
            problems.append(f"task {tid}: image missing or changed ({t['image_path']})")
    r["answer_keys_recomputed"] = f"{keys_ok}/{len(tasks)}"
    r["images_match_hash"] = f"{imgs_ok}/{len(tasks)}"

    # 3 + 4: cached responses and scores
    in_cache = scores_ok = 0
    vm = {}
    for tr in trials:
        spec = specs.get(tr["task_id"])
        if spec is None:
            problems.append(f"trial on unknown task {tr['task_id']}")
            continue
        if not r["mock"]:
            m = vm.setdefault(tr["model"], models.get(tr["model"]))
            img = (out / tr["image_path"].replace("\\", "/")).read_bytes()
            key = models.ResponseCache.key(m.model_id, m.provider, spec.question + ANSWER_INSTRUCTIONS,
                                           hashlib.sha256(img).hexdigest(), m.settings)
            if cache.get(key) == tr["raw_response"]:
                in_cache += 1
            else:
                problems.append(f"{tr['model']} on {tr['task_id']}: response not found in cache")
        parsed, ok = scorer.score(spec, tr["raw_response"])
        if bool(ok) == bool(tr["correct"]) and _close(parsed, tr["parsed"]):
            scores_ok += 1
        else:
            problems.append(f"{tr['model']} on {tr['task_id']}: rescored {parsed!r}/{ok}, saved "
                            f"{tr['parsed']!r}/{tr['correct']}")
    r["responses_in_cache"] = "mock models are not cached" if r["mock"] else f"{in_cache}/{len(trials)}"
    r["scores_match"] = f"{scores_ok}/{len(trials)}"

    # 5: staircases
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for tr in trials:
        groups[(tr["model"], tr["capability"], tr["knob"])].append(tr)
    fits_ok = 0
    for k, ts in groups.items():
        kd = capabilities.get(k[1]).knobs()[k[2]]
        f = refit([t["level"] for t in ts], [bool(t["correct"]) for t in ts], kd.n_levels, run["reversals"],
                  run["seed"])
        s = saved.get(k)
        if s and all(_close(f[x], s[x]) for x in ("status", "threshold_level", "ci_level", "reversals")):
            fits_ok += 1
        else:
            problems.append(f"{'/'.join(k)}: refit {f} differs from thresholds.json")
    r["thresholds_match"] = f"{fits_ok}/{len(groups)}"
    r["problems"] = problems[:50]
    r["ok"] = not problems
    (out / "rescore.json").write_text(json.dumps(r, indent=1, sort_keys=True))
    return r
