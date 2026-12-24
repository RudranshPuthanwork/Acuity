"""acuity CLI.

  acuity run --seed 2026 --models mock-frontier,mock-small        # offline, no keys
  acuity run --seed 2026 --models gemini-flash,gemini-flash-lite,gemma-4
  acuity mutate                                                    # mutation test of the gates
  acuity report --out results/run                                  # rebuild the HTML report
  acuity reproduce --out results/run                               # replay from cache, compare hashes
  acuity rescore --out results/run                                 # re-check keys, cache, scores, fits (any OS)
  acuity sample --capability gauge --knob divisions --level 5      # render one task to look at
  acuity models --check                                            # verify model ids / keys
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from pathlib import Path


def _load_env() -> None:
    p = Path(".env")
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                v = v.split(" #", 1)[0].split("\t#", 1)[0]  # inline comment, as in .env.example
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def main(argv: list[str] | None = None) -> int:
    _load_env()
    ap = argparse.ArgumentParser(
        prog="acuity", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Acuity: an eye exam for vision models. Finds the difficulty level where each model drops to "
                    "50% correct, on tasks whose answers are proven by code.",
        epilog="""first time? open the app:  acuity ui
or from the command line:
  acuity run --capabilities gauge,screen_state --trials 14 --out results/quick   # 1 minute, no key
  then open results/quick/report/index.html

test your own model (any OpenAI-compatible server, or Google / OpenRouter / Ollama):
  OPENAI_API_KEY=... acuity run --models openai:gpt-5-mini --out results/mine
  ACUITY_OPENAI_BASE_URL=http://localhost:8000/v1 acuity run --models openai:<served model> --out results/mine
  acuity run --models gemini-flash-lite --capabilities screen_table,screen_state --out results/agent

check results without a key:  acuity rescore --out results/real""")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="generate, validate, evaluate with staircases, report")
    r.add_argument("--seed", type=int, default=2026, help="same seed, same tasks and images (default 2026)")
    r.add_argument("--models", default="mock-frontier,mock-small",
                   help="comma-separated: names from `acuity models`, or <provider>:<model id> with provider "
                        "google, openai, openrouter or ollama (default: the two offline mock models)")
    r.add_argument("--capabilities", default="gauge,counting,arrows,screen_table,screen_state",
                   help="comma-separated, from: gauge, counting, arrows, screen_table, screen_state")
    r.add_argument("--knobs", default=None, help="comma-separated knob names to sweep (default: all)")
    r.add_argument("--trials", type=int, default=30, help="max trials per staircase")
    r.add_argument("--reversals", type=int, default=8, help="stop a staircase after this many reversals")
    r.add_argument("--blind", default=None, help="text-only model for the needs_image gate")
    r.add_argument("--out", default="results/run", help="output folder; its report is <out>/report/index.html")

    m = sub.add_parser("mutate", help="inject bugs into generators and show the gates catch them")
    m.add_argument("--n", type=int, default=8)
    m.add_argument("--out", default="results/mutation")

    rp = sub.add_parser("report", help="rebuild the HTML report of a run")
    rp.add_argument("--out", default="results/run")

    rs = sub.add_parser("rescore", help="re-check a run from its files and the cache: no key, no rendering")
    rs.add_argument("--out", required=True)
    rr = sub.add_parser("reproduce", help="rerun from cache with no keys and compare output hashes")
    rr.add_argument("--out", default="results/run")

    s = sub.add_parser("sample", help="render one task (for eyeballing)")
    s.add_argument("--capability", default="gauge")
    s.add_argument("--knob", default=None)
    s.add_argument("--level", type=int, default=0)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--theme", default="light")
    s.add_argument("--png", default="sample.png")

    tr = sub.add_parser("try", help="ask one model one sample task and score the reply (check your own model works)")
    tr.add_argument("--model", required=True, help="e.g. python:examples/my_model.py, hf:<id>, http:<url>, ollama:<id>")
    tr.add_argument("--capability", default="gauge")
    tr.add_argument("--knob", default=None)
    tr.add_argument("--level", type=int, default=0)
    tr.add_argument("--seed", type=int, default=1)
    tr.add_argument("--json", action="store_true", help="print one JSON object (used by the app)")

    ui = sub.add_parser("ui", help="open the Acuity app in your browser (runs, live progress, reports, tasks)")
    ui.add_argument("--host", default=None, help="default 127.0.0.1; use 0.0.0.0 inside Docker")
    ui.add_argument("--port", type=int, default=None, help="default 8765")
    ui.add_argument("--no-browser", action="store_true")
    ui.add_argument("--public", action="store_true",
                    help="host the app for anyone: mock models only, no keys, no code; listens on 0.0.0.0:$PORT")
    mo = sub.add_parser("models", help="list models and check keys / ids")
    mo.add_argument("--check", action="store_true")

    a = ap.parse_args(argv)

    if a.cmd == "run":
        from acuity.report import build_report
        from acuity.runner import run

        info = run(a.models.split(","), a.capabilities.split(","), a.seed, Path(a.out), a.trials, a.reversals,
                   a.blind, knobs=a.knobs.split(",") if a.knobs else None)
        print(json.dumps(info, indent=1))
        print("report:", build_report(Path(a.out)))
    elif a.cmd == "mutate":
        from acuity.mutation import run_mutation

        rep = run_mutation(Path(a.out), n=a.n)
        print(f"{rep['caught']}/{rep['total']} mutants caught")
        return 0 if rep["caught"] == rep["total"] else 1
    elif a.cmd == "report":
        from acuity.report import build_report

        print(build_report(Path(a.out)))
    elif a.cmd == "rescore":
        from acuity.rescore import rescore

        res = rescore(Path(a.out))
        for k in ("answer_keys_recomputed", "images_match_hash", "responses_in_cache", "scores_match",
                  "thresholds_match"):
            print(f"  {k.replace('_', ' '):24s} {res[k]}")
        for p in res["problems"][:10]:
            print("  !!", p)
        print("RESCORED: every check passed" if res["ok"] else f"RESCORE FAILED: {len(res['problems'])} problems")
        return 0 if res["ok"] else 1
    elif a.cmd == "reproduce":
        from acuity.runner import compare_manifests, run

        out = Path(a.out)
        info = json.loads((out / "run.json").read_text())
        os.environ["ACUITY_REPLAY"] = "1"
        tmp = out.parent / (out.name + "_replay")
        run(info["models"], info["capabilities"], info["seed"], tmp, info["max_trials"], info["reversals"],
            info["blind_model"], log=lambda *_: None, knobs=info.get("knobs"))
        diffs = compare_manifests(out / "manifest.json", tmp / "manifest.json")
        if diffs:
            print(f"REPRODUCE FAILED: {len(diffs)} files differ, e.g. {diffs[:5]}")
            print("Re-rendering is byte-identical only inside the Docker image or on the machine that made the run "
                  "(fonts and Chromium differ). To check this run anywhere without re-rendering, run: "
                  f"acuity rescore --out {out.as_posix()}")
            return 1
        n = len(json.loads((out / "manifest.json").read_text()))
        print(f"REPRODUCED: all {n} output files byte-identical (0 API calls, replayed from cache)")
        shutil.rmtree(tmp)
    elif a.cmd == "sample":
        from acuity import capabilities
        from acuity.render import Renderer

        cap = capabilities.get(a.capability)
        spec = cap.make_spec(random.Random(a.seed), cap.full_levels(a.knob, a.level), a.seed, a.theme)
        with Renderer() as R:
            rnd = R.render(cap.render_body(spec), a.theme, cap.width, cap.height)
        Path(a.png).write_bytes(rnd.png)
        print(json.dumps({"question": spec.question, "answer": spec.answer, "tolerance": spec.tolerance,
                          "rederived": cap.rederive(rnd.dom, spec.question),
                          "legibility": cap.legibility(spec, rnd.dom), "png": a.png}, indent=1))
    elif a.cmd == "try":
        return _try(a)
    elif a.cmd == "ui":
        from acuity.ui.server import serve

        port = a.port or (int(os.environ.get("PORT") or 8765) if a.public else 8765)
        serve(a.host or ("0.0.0.0" if a.public else "127.0.0.1"), port,
              open_browser=not (a.no_browser or a.public), public=a.public)
    elif a.cmd == "models":
        from acuity import models

        for name in models.MODELS:
            mdl = models.get(name)
            state = "ready" if mdl.available() else f"needs {models.key_hint(name)}"
            print(f"{name:18s} {mdl.provider:10s} {mdl.model_id:38s} {state}")
        print("\nAny other model: --models <provider>:<model id>, provider one of "
              f"{', '.join(models.PROVIDERS)}. Example: --models openai:gpt-5-mini")
        if a.check:
            _check_google()
    return 0


def _try(a: argparse.Namespace) -> int:
    """One task, one model, no gates: the quickest check that a model is wired up. Replies are cached."""
    import base64
    import time

    from acuity import capabilities, models, scorer
    from acuity.render import Renderer

    out: dict = {"model": a.model}
    try:
        mdl = models.get(a.model, models.ResponseCache("cache/responses.jsonl"))
        out["provider"] = mdl.provider
        cap = capabilities.get(a.capability)
        spec = cap.make_spec(random.Random(a.seed), cap.full_levels(a.knob, a.level), a.seed, "light")
        with Renderer() as R:
            png = R.render(cap.render_body(spec), "light", cap.width, cap.height).png
        t0 = time.time()
        raw = mdl.ask(png, spec.question)
        parsed, ok = scorer.score(spec, raw)
        out.update(ok=True, question=spec.question, answer=spec.answer, reply=raw, parsed=parsed, correct=ok,
                   seconds=round(time.time() - t0, 2), cached=mdl.cache_hits > 0,
                   image="data:image/png;base64," + base64.b64encode(png).decode())
    except SystemExit as e:
        out.update(ok=False, error=str(e))
    except Exception as e:  # noqa: BLE001  (show the model's own error to the person wiring it up)
        out.update(ok=False, error=f"{type(e).__name__}: {e}")
    if a.json:
        print("@@TRY" + json.dumps(out, default=str))
    else:
        if out["ok"]:
            print(f"question: {out['question']}\nreply:    {out['reply']!r}\nparsed:   {out['parsed']!r}\n"
                  f"answer:   {out['answer']!r}  ->  {'RIGHT' if out['correct'] else 'WRONG'}"
                  f"  ({out['seconds']} s{', cached' if out['cached'] else ''})")
        else:
            print("could not get an answer:", out["error"])
    return 0 if out["ok"] else 1


def _check_google() -> None:
    import requests

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("GEMINI_API_KEY not set: skipping Google model-id check")
        return
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key},
                     params={"pageSize": 1000}, timeout=30)
    if not r.ok:
        print(f"Google model list failed: HTTP {r.status_code} {r.text[:200]}")
        return
    names = sorted(m["name"].removeprefix("models/") for m in r.json().get("models", []))
    print("Google models visible to this key that look relevant:")
    for n in names:
        if any(s in n for s in ("flash", "gemma", "pro")):
            print("  ", n)


if __name__ == "__main__":
    sys.exit(main())
