# Acuity: technical explanation

**Challenge 02, Visual Task Factory.** Acuity generates synthetic images and visual questions whose answers are
computed and independently verified by code. It then measures *where* each multimodal model stops seeing,
instead of reporting one accuracy number on a fixed benchmark that frontier models already ace.

## 1. The problem with fixed benchmarks
Public visual-task entries report 97–100% accuracy on their own easy/medium/hard tiers. A benchmark every model
aces tells a model builder nothing about where to improve. Acuity treats a model like a patient at an
optometrist. It turns **one** difficulty knob up at a time until the model fails, then reports the exact level
where accuracy crosses 50%. We call that number the model's **prescription** for that knob.

## 2. Pipeline (one command: `acuity run --seed 2026`)
```
seeded spec ──► answer computed in Python ──► HTML/SVG page ──► headless Chromium ──► PNG + DOM read-back
                                                                                        │
                                   6 validation gates (all must pass, rejections logged) ◄┘
                                                                                        │
model answers (strict JSON, every response cached) ◄── adaptive staircase picks next level ◄┘
        │
        └──► logistic fit + bootstrap CI ──► thresholds.json, report, frontier set, manifest of hashes
```
1. **Spec.** A seeded generator samples scene data plus knob levels. All randomness comes from
   `random.Random(seed)`, so the same seed produces the same bytes.
2. **Answer first.** `answer(spec)` computes the ground truth before any image exists. No model ever writes an
   answer.
3. **Render.** The spec becomes a real HTML/SVG page in one of 5 themes, and Playwright screenshots it. Elements
   carry `data-ac` tags that say what they *are* (tick, arrow, cell, button), never what the answer is.
4. **Validate.** The 6 gates are described in §4.
5. **Evaluate.** Free-tier models (Google AI Studio: Gemini Flash-Lite, Gemini Flash, Gemma 4; optionally local
   Qwen-VL via Ollama) answer in strict JSON. Every response is cached in `cache/responses.jsonl`, keyed by a
   hash of the model, prompt, image and settings. That makes reruns free and lets anyone re-score the results
   offline with no API key (`ACUITY_REPLAY=1`).
6. **Search for the edge.** For each model, capability and knob, a 1-up/1-down staircase (the psychophysics
   method used in eye tests) raises difficulty after a correct answer and lowers it after a wrong one. Each step
   uses a fresh validated task. It stops after 8 reversals. A maximum-likelihood logistic fit gives the 50%
   point, with a 90% bootstrap confidence interval. Tasks are keyed by (seed, capability, knob, level, visit),
   so every model that reaches a level sees the same task, which makes cross-model comparisons paired.

## 3. Capabilities and knobs (5 capabilities, 17 knobs)
| Capability | Real-world use | Knobs (each swept alone, others held at base) |
|---|---|---|
| Analog gauge reading | instrument panels, HMIs | minor divisions, label sparsity, needle-to-scale gap |
| Counting under clutter | shelf audits, inventory | target count, overlap, look-alike hue distance, item size |
| Arrow-diagram tracing | flowcharts, pipelines, service maps | boxes, **exact** number of crossing arrows, curvature, arrowhead size |
| Admin-screen table lookup | computer-use and browser agents | rows, look-alike order IDs, row guides (zebra, dividers) |
| Disabled-control detection | agents deciding what is clickable | disabled-button opacity, toolbar size, button style mix |

The two screen capabilities render a realistic SaaS admin page (sidebar, search, toolbar, orders table). They
are aimed at agentic AI evaluation, where misreading a row or clicking a disabled button means the agent takes
the wrong action.

## 4. Why every answer is right: 6 gates
| Gate | What it checks |
|---|---|
| `rederive` | A second, independent solver reads only the rendered page (DOM geometry, computed colours, text, visibility) and must reach the same answer. It never sees the spec. |
| `legibility` | Pixel-size, contrast and occlusion floors (e.g. ticks ≥ 3 px apart, fruit ≥ 50% visible, arrowheads ≥ 5 px, table font ≥ 11 px, disabled-vs-enabled contrast ≥ 1.25). Hard for a model, never unreadable for a person. |
| `unambiguous` | The right answer is separated from the nearest wrong one (e.g. the needle sits on a tick, and the arrow tip is > 12 px from any other box). |
| `needs_image` | A text-only model given only the question must not get it right. |
| `look_invariant` | The same scene re-rendered in an opposite-luminance theme gives the same answer. |
| `not_duplicate` | The perceptual hash is far from every accepted task with the same answer. |

**Mutation test (`make mutate`).** We inject 19 realistic generator bugs, including off-by-one answers, a needle
drawn on the wrong tick, reversed arrows, an answer read from the neighbouring table row, a disabled button drawn
as enabled, the answer leaked into the question, a theme that changes the layout, and an ignored seed. **All 19
are caught**, each by the gate designed for it, while un-mutated controls pass (88–100%). This shows the gates
discriminate rather than reject everything. Evidence: `results/mutation/mutation_report.md`.

**Scorer.** Answers are parsed strictly. Hedges such as "40 or 45" or "Auth or Queue" earn no credit. Numbers
are scored within a stated tolerance, and labels are matched case-insensitively against the listed options.
Tests are in `tests/test_scorer.py`.

**Reproducibility.** `make reproduce` replays a run from the cache with no key and checks every output file
against `manifest.json`. The mock demo reproduces 767 files byte-identically.

## 5. Results
- **Real models:** `results/real/` (thresholds.json, trials.jsonl, report/index.html). Gemini Flash-Lite was
  swept on every knob. *Final numbers are in the report and `results/real/thresholds.json`.*
- **Offline demo:** `results/mock-demo/` runs on simulated models with hidden thresholds, labelled MOCK. It
  proves the staircase recovers known breaking points. It produced 540 validated tasks and 221 frontier tasks.
- **Frontier set:** `frontier/frontier.jsonl` + PNGs. These are validated tasks every tested model got wrong,
  which is the kind of evaluation and RLVR training data that frontier labs buy.
- A notable real finding: on counting, Flash-Lite ignores the "has a green leaf" condition at every item size.
  Its failure is attribute filtering, not small objects, which is something a single accuracy number would hide.

## 6. Honest limits
- Free tiers only. Gemini Flash allows about 20 requests a day, so it gets a one-knob spot check rather than
  full curves. Gemma 4 runs were interrupted by Google 503 "high demand" errors. A model that keeps failing is
  skipped and listed under `dropped_models` in `run.json`, and a rerun resumes from the cache.
- Byte-identical rendering across machines is guaranteed inside the Docker image (pinned Chromium and fonts).
  Native runs reproduce on the same machine.
- Thresholds from about 20 trials have wide confidence intervals, which the report shows.

## 7. Engineering
Python 3.10+, Playwright/Chromium, NumPy, Pillow. 75 tests, a Dockerfile, GitHub Actions CI (regenerate a
sample and replay it with no keys), and a Makefile (`test`, `demo`, `mutate`, `real`, `reproduce`). The repo
contract is in `CLAUDE.md`.
