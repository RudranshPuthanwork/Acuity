"""`acuity run`: for every model x capability x knob, run a staircase over fresh validated tasks, then write
tasks, trials, thresholds ('prescriptions'), gate stats, rejections, the frontier set and a manifest of hashes.

Tasks are keyed by (seed, capability, knob, level, visit) so every model that reaches the same level sees the
same task sequence: comparisons across models are paired, and each task is rendered and validated once.
"""
from __future__ import annotations

import hashlib
import os
import json
import shutil
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from acuity import capabilities, models, scorer
from acuity.factory import GATES, Factory
from acuity.render import Renderer
from acuity.schema import Task, Trial
from acuity.staircase import StaircaseResult, level_to_value, run_staircase


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(model_names: list[str], cap_names: list[str], seed: int, out: Path, max_trials: int = 30,
        reversals: int = 8, blind: str | None = None, log=print, knobs: list[str] | None = None) -> dict[str, Any]:
    out = Path(out)
    if out.exists():  # empty it rather than delete it, so a Docker bind mount can be the output folder
        for child in out.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    out.mkdir(parents=True, exist_ok=True)
    cache = models.ResponseCache("cache/responses.jsonl")
    ms = {n: models.get(n, cache) for n in model_names}
    for n, m in ms.items():
        if not m.available() and os.environ.get("ACUITY_REPLAY") != "1":
            raise SystemExit(f"model {n} needs {models.key_hint(n)}. Put the key in .env (copy .env.example), "
                             f"or try it offline first with --models mock-frontier,mock-small.")
    any_real = any(not models.is_mock(n) for n in model_names)
    blind_name = blind or models.BLIND_MODEL["real" if any_real else "mock"]
    if not blind and any_real and os.environ.get("ACUITY_REPLAY") != "1" and not models.get(blind_name).available():
        # No Gemini key (for example, testing only your own local model): ask a text-capable model under test,
        # and fall back to the offline stand-in only if there is none. run.json records which model was used.
        text_ok = {"google", "openai", "openrouter", "ollama", "local"}
        blind_name = next((n for n in model_names if models.get(n).provider in text_ok), "mock-small")
        log(f"needs_image gate: {models.BLIND_MODEL['real']} has no key, so {blind_name} answers the text-only check")
    blind_model = models.get(blind_name, cache)

    # Machine-readable progress for the GUI (`acuity ui`): one "@@{json}" line per event when ACUITY_EVENTS=1.
    events = os.environ.get("ACUITY_EVENTS") == "1"

    def emit(**ev: Any) -> None:
        if events:
            print("@@" + json.dumps(ev, default=str), flush=True)

    plan = [(m, c, k, capabilities.get(c).knobs()[k].n_levels) for c in cap_names
            for k in capabilities.get(c).knobs() if not knobs or k in knobs for m in model_names]
    emit(ev="plan", staircases=[{"model": m, "capability": c, "knob": k, "n_levels": n} for m, c, k, n in plan],
         max_trials=max_trials)

    tasks: dict[tuple, Task | None] = {}
    accepted: dict[str, Task] = {}
    results: list[StaircaseResult] = []
    built = Counter()
    dropped: dict[str, str] = {}

    with Renderer() as R:
        fac = Factory(R, out, blind_model)
        for cname in cap_names:
            cap = capabilities.get(cname)
            for knob, kd in cap.knobs().items():
                if knobs and knob not in knobs:
                    continue
                for mname, model in ms.items():

                    def trial_fn(level: int, visit: int, cap=cap, knob=knob, kd=kd, mname=mname, model=model
                                 ) -> Trial | None:
                        key = (seed, cap.name, knob, level, visit)
                        if key not in tasks:
                            n_before = len(fac.rejections)
                            tasks[key] = fac.build_accepted(cap, cap.full_levels(knob, level), key)
                            built[cap.name] += 1 + (len(fac.rejections) - n_before)
                            if tasks[key] is not None:
                                accepted[tasks[key].task_id] = tasks[key]
                            emit(ev="tasks", capability=cap.name, built=built[cap.name],
                                 accepted=sum(1 for t in accepted.values() if t.spec.capability == cap.name))
                        task = tasks[key]
                        if task is None:
                            return None
                        raw = model.ask(task._png, task.spec.question,  # type: ignore[attr-defined]
                                        meta={"spec": task.spec, "sweep": (knob, level, kd.n_levels)})
                        parsed, ok = scorer.score(task.spec, raw)
                        emit(ev="trial", model=mname, capability=cap.name, knob=knob, level=level, correct=bool(ok),
                             task_id=task.task_id, image=f"{out.as_posix()}/{task.image_path}".replace("\\", "/"))
                        return Trial(mname, cap.name, knob, level, task.task_id, raw, parsed, ok,
                                     image_path=task.image_path, truth=task.spec.answer)

                    if mname in dropped:
                        continue
                    try:
                        res = run_staircase(mname, cap.name, knob, kd.n_levels, trial_fn, max_trials=max_trials,
                                            reversals=reversals, seed=seed)
                    except (models.QuotaExhausted, models.ProviderUnavailable, models.CacheMiss) as e:
                        # keep going with the other models; this model's finished calls stay cached, so a
                        # rerun of the same command resumes it. In replay, a cache miss marks the same point
                        # where the original run stopped, so the replay stops there too.
                        dropped[mname] = f"{cap.name}/{knob}: {e}"
                        log(f"  !! {mname} skipped from {cap.name}/{knob} on: {e}")
                        emit(ev="dropped", model=mname, capability=cap.name, knob=knob, reason=str(e)[:300])
                        continue
                    results.append(res)
                    emit(ev="staircase", model=mname, capability=cap.name, knob=knob, status=res.status,
                         threshold=res.threshold, trials=len(res.trials))
                    log(f"  {mname:18s} {cap.name}/{knob:12s} trials={len(res.trials):2d} "
                        f"reversals={res.reversals} threshold={res.threshold} [{res.status}]")
        fac.write_logs()

    # ---- outputs ----
    with (out / "tasks.jsonl").open("w") as f:
        for t in sorted(accepted.values(), key=lambda t: t.task_id):
            f.write(json.dumps(t.to_dict(), sort_keys=True, default=str) + "\n")
    with (out / "trials.jsonl").open("w") as f:
        for r in results:
            for t in r.trials:
                f.write(json.dumps(asdict(t), sort_keys=True, default=str) + "\n")

    thresholds = []
    for r in results:
        kd = capabilities.get(r.capability).knobs()[r.knob]
        thresholds.append({
            "model": r.model, "mock": models.is_mock(r.model), "capability": r.capability, "knob": r.knob,
            "unit": kd.unit, "status": r.status, "trials": len(r.trials), "reversals": r.reversals,
            "threshold_level": r.threshold, "ci_level": r.ci, "slope": r.slope,
            "threshold_value": level_to_value(kd.values, r.threshold) if r.threshold is not None else None,
            "ci_value": sorted(level_to_value(kd.values, c) for c in r.ci) if r.ci else None,
            "accuracy": round(sum(t.correct for t in r.trials) / max(1, len(r.trials)), 3),
        })
    (out / "thresholds.json").write_text(json.dumps(thresholds, indent=1, sort_keys=True))

    # gate statistics: how many candidates each gate rejected, per capability
    gstats: dict[str, Any] = {}
    for cname in cap_names:
        rej = [r for r in fac.rejections if r["capability"] == cname]
        n_acc = sum(1 for t in accepted.values() if t.spec.capability == cname)
        by_gate = Counter(g for r in rej for g in r["failed"])
        gstats[cname] = {"candidates": n_acc + len(rej), "accepted": n_acc, "rejected": len(rej),
                         "rejected_by_gate": {g: by_gate.get(g, 0) for g in GATES}}
    (out / "gates_report.json").write_text(json.dumps(gstats, indent=1, sort_keys=True))

    # frontier set: validated tasks that every model that saw them got wrong
    seen: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        for t in r.trials:
            seen[t.task_id].append(t.correct)
    frontier = [accepted[tid] for tid, oks in sorted(seen.items()) if oks and not any(oks) and len(oks) >= 1]
    fdir = out / "frontier"
    (fdir / "images").mkdir(parents=True)
    with (fdir / "frontier.jsonl").open("w") as f:
        for t in frontier:
            shutil.copy(out / t.image_path, fdir / "images" / Path(t.image_path).name)
            f.write(json.dumps({"task_id": t.task_id, "image": f"images/{Path(t.image_path).name}",
                                "question": t.spec.question, "answer": t.spec.answer,
                                "tolerance": t.spec.tolerance, "capability": t.spec.capability,
                                "knobs": t.spec.knobs, "models_failed": len(seen[t.task_id])},
                               sort_keys=True) + "\n")

    run_info = {"seed": seed, "models": model_names, "capabilities": cap_names, "knobs": knobs or None, "blind_model": blind_name,
                "max_trials": max_trials, "reversals": reversals, "mock": not any_real,
                "calls_sent": {n: m.calls_sent for n, m in ms.items()},
                "cache_hits": {n: m.cache_hits for n, m in ms.items()},
                "accepted_tasks": len(accepted), "dropped_models": dropped, "frontier_tasks": len(frontier)}
    (out / "run.json").write_text(json.dumps(run_info, indent=1, sort_keys=True))
    write_manifest(out)
    return run_info


def write_manifest(out: Path) -> None:
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "manifest.json"
                   and "report" not in p.parts and p.name not in ("run.json", "rescore.json"))
    man = {p.relative_to(out).as_posix(): _sha(p) for p in files}
    (out / "manifest.json").write_text(json.dumps(man, indent=1, sort_keys=True))


def compare_manifests(a: Path, b: Path) -> list[str]:
    def load(p: Path) -> dict[str, str]:  # manifests written on Windows use backslashes
        return {k.replace("\\", "/"): v for k, v in json.loads(Path(p).read_text()).items()}

    ma, mb = load(a), load(b)
    diffs = [k for k in sorted(set(ma) | set(mb)) if ma.get(k) != mb.get(k)]
    return diffs
