# CLAUDE.md: Acuity build contract

Acuity is our entry for the Innodata AI Hackathon, Challenge 02 "Visual Task Factory". It is an eye exam for
vision models: it generates synthetic visual tasks with answers proven correct, then turns ONE difficulty knob
up at a time with an adaptive staircase until each model breaks, and reports that breaking point (its
"prescription"). Judging: Working Implementation 25%, Accuracy & Validation 25%, Meaningful Variation 20%,
Originality & Engineering 15%, Practical Impact & Clarity 15%. Deadline: submit Sun 6 Dec 2026, 23:59 IST via the Participant Dashboard (video optional).

## Non-negotiable rules
1. **No model ever writes an answer.** `Capability.answer(spec)` computes ground truth from the spec in plain
   Python before any image exists.
2. **The independent solver must stay independent.** `Capability.rederive(dom, question)` reads ONLY the
   browser DOM read-back (geometry, computed colour, text, visibility) plus the question text. It must not read
   `spec.data` and must not call `answer()` or share helpers with it beyond public vocabularies (e.g. what the
   word "red" means).
3. **`data-ac="<kind>"` says what an element IS (tick, label, needle, fruit, leaf), never the answer.** Never
   add attributes like `data-target` or `data-value` that leak the answer to the solver.
4. **A task ships only if it passes all 6 gates** (`acuity/factory.py`): rederive, legibility, unambiguous,
   needs_image, look_invariant, not_duplicate. Never weaken a gate to make numbers look better; if a level can't
   produce valid tasks, change the knob's range.
5. **Hard for the model, never unreadable for a person.** Every knob's hardest level must still pass
   legibility floors. Floors live in each capability's `legibility()`.
6. **Determinism.** Same seed -> same bytes. All randomness flows from `random.Random(seed)`; never use the
   global RNG, time, or dict ordering that varies. `make reproduce` must print REPRODUCED.
7. **Every model response is cached** in `cache/responses.jsonl`. Never delete or rewrite the cache; it is what
   lets judges re-score with no key (`ACUITY_REPLAY=1`).
8. **Mock results are labelled MOCK** everywhere. Never present mock numbers as real model results.
9. Keys live in `.env` only (see `.env.example`). Never commit `.env`.
10. Every generator change ships with tests; every new gate or capability gets mutants in `acuity/mutation.py`.

## Layout
```
acuity/schema.py          KnobDef, TaskSpec, Task, GateResult, Trial (shared types)
acuity/render.py          HTML/SVG -> PNG with headless Chromium + DOM read-back; themes; contrast helpers
acuity/capabilities/      base.py (interface), gauge.py, counting.py, arrows.py, screens.py (screen_table,
                          screen_state), __init__.py (REGISTRY)
acuity/factory.py         spec -> render -> 6 gates; rejection log; dHash
acuity/scorer.py          strict JSON answer parsing + tolerance scoring + choice (label) scoring (pinned by tests/test_scorer.py)
acuity/models/            base.py (cache, replay, rate limit), providers.py (Google, OpenRouter, Ollama),
                          mock.py (simulated patients with hidden thresholds), __init__.py (registry, ids)
acuity/staircase.py       1-up/1-down staircase, logistic MLE fit, bootstrap CI
acuity/runner.py          model x capability x knob staircases; writes tasks/trials/thresholds/gates/frontier
acuity/mutation.py        19 injected generator bugs; each must be caught by its designed gate
acuity/rescore.py         re-check a saved run (keys, image hashes, cached replies, scores, fits) with no key
acuity/report.py          static HTML report (prescriptions, curves, validation, gallery, frontier, variation)
acuity/cli.py             `acuity run|mutate|report|rescore|reproduce|sample|models|ui`
acuity/ui/               local web app (`acuity ui`): stdlib server.py + static/ front end; reads results/, runs the CLI
results/                  committed outputs: mock-demo/, mutation/, real/ (from cached real runs)
```

## Capability interface (`acuity/capabilities/base.py`)
- `knobs() -> dict[str, KnobDef]`: each knob has ordered `values` (level 0 easiest) and a `base_level` used
  while another knob is swept. 4 to 9 levels per knob.
- `make_spec(rng, levels, seed, theme) -> TaskSpec`: sample the scene; set `answer` via `self.answer(spec)` and
  set `tolerance`.
- `answer(spec)`, `render_body(spec) -> str` (SVG/HTML using CSS vars `--bg --fg --muted --panel --accent`),
  `rederive(dom, question)`, `legibility(spec, dom) -> list[str]`, optional `ambiguity(spec, rederived)`.
- Elements the question depends on carry `data-ac`; add `data-ac-sample="1"` to measure occlusion
  (`visible_frac`).

## Adding a capability (checklist)
1. New file in `acuity/capabilities/`, register it in `__init__.py`.
2. 3 or 4 knobs, each tied to a real-world failure mode, hardest level still legible.
3. Tests in `tests/test_capabilities.py` (they are parametrized over capabilities: add the name).
4. At least 2 mutants in `acuity/mutation.py` (one answer bug caught by rederive, one render/legibility bug).
5. `acuity sample --capability <name> --knob <k> --level <max>` and LOOK at the PNG.
6. `make test demo mutate` green.

## Commands
`make ui` · `make test` · `make demo` (mock, offline) · `make mutate` · `make real` (needs GEMINI_API_KEY) ·
`make reproduce` · `acuity sample ...` · `acuity models --check`

## Models (free only)
gemini-flash, gemini-flash-lite, gemma-4 via one Google AI Studio key; qwen-vl-local via Ollama;
nemotron-or via OpenRouter :free (50 req/day; spot check only). Ids are env-overridable in `.env`; confirm with
`acuity models --check`. Blind (text-only) model for the needs_image gate: gemini-flash-lite in real runs.
