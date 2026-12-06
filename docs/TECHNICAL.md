# Acuity: technical explanation

**Innodata AI Hackathon, Track 2 (Visual Problem and Model Evaluation).** Acuity generates synthetic images and
visual questions whose answers are computed and independently verified by code. It then measures *where* each
multimodal model stops seeing, instead of reporting one accuracy number on a fixed benchmark that frontier models
already ace.

Contents: 1 problem · 2 pipeline · 3 design decisions · 4 core assumptions · 5 capabilities and the variation
strategy · 6 validation · 7 findings · 8 models and tools used · 9 reused components · 10 honest limits ·
11 engineering

## 1. The visual problem and why it matters
Vision-language models are now asked to read instrument panels, count stock on shelves, follow flowcharts and
operate admin screens as agents. In all of these, one misread value or one wrong row is a wrong action. Public
visual benchmarks report 97–100% on their own easy/medium/hard tiers, and that tells a model builder nothing
about where to improve.

Acuity treats a model like a patient at an optometrist. It turns **one** difficulty knob up at a time (more
dial divisions, more crossing arrows, a fainter disabled button) until the model fails, and reports the exact
level where accuracy crosses 50%. We call that number the model's **prescription** for that knob.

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
4. **Validate.** Six gates, described in §6.
5. **Evaluate.** Models answer in strict JSON. Every response is cached in `cache/responses.jsonl`, keyed by a
   hash of the model, prompt, image and settings.
6. **Search for the edge.** For each model, capability and knob, a 1-up/1-down staircase raises difficulty
   after a correct answer and lowers it after a wrong one. Each step uses a fresh validated task. It stops after
   8 reversals (at least 20 trials, at most `--trials`). A maximum-likelihood logistic fit gives the 50% point,
   with a 90% bootstrap confidence interval. Tasks are keyed by (seed, capability, knob, level, visit), so
   every model that reaches a level sees the same task, which makes cross-model comparisons paired.
7. **Report.** A static HTML page (`results/<run>/report/index.html`) shows the eye chart, prescriptions with
   confidence intervals, difficulty ladders, curves, staircase traces, gate statistics, the mutation test, a
   failure gallery and the frontier set.

## 3. Design decisions
| Decision | Why |
|---|---|
| **Threshold search, not a fixed test set** | A fixed set saturates as soon as models improve. A staircase adapts: it spends trials near each model's edge, and a new model just gets a new number. 20 trials per knob is enough to locate a threshold, where a fixed grid would need hundreds. |
| **One knob at a time** | If two things get harder at once, a failure can't be attributed. Sweeping one knob while all others sit at a base level makes each threshold causal for that knob. |
| **Render with a real browser (HTML/SVG + Chromium)** | Real dashboards and admin screens *are* HTML. A browser also gives us a DOM read-back (geometry, computed colour, visibility) to check the picture against, which pixel-only generators can't. |
| **Answer first, then a second, independent solver** | The generator's `answer()` reads the spec. The `rederive()` solver reads only what the browser actually drew. They share no code beyond public vocabulary (what "red" means), so a bug in either one shows up as a disagreement. |
| **Strict scoring** | Answers must be a JSON value or a single number. Hedges such as "40 or 45" or "Auth or Queue" are wrong. Numbers have a stated tolerance; labels are matched case-insensitively against the listed options. |
| **Legibility floors on every knob's hardest level** | "Hard for a model, never unreadable for a person." If a level can't produce legible tasks, we shrink the knob's range rather than weaken a gate. |
| **Cache every response** | Free tiers have tight quotas. The cache makes reruns free, lets an interrupted run resume, and lets anyone re-score the results with no API key. |
| **Mock models with hidden thresholds** | They let the whole pipeline (and CI) run offline, and prove the staircase recovers a known breaking point. They are labelled MOCK everywhere. |
| **Frontier-set export** | Tasks every tested model failed, with code-proven answers, are evaluation or RLVR training data right at the edge of current ability. |

## 4. Core assumptions
- **A person can read every task.** Floors (ticks ≥ 3 px apart, fruit ≥ 50% visible, arrowheads ≥ 5 px, table
  font ≥ 11 px, disabled-vs-enabled contrast ≥ 1.25) are set so that the hardest level is still readable. A
  blind human audit of the hardest tasks checks this (see `validation/` when present).
- **The browser's DOM is an honest description of the picture.** We screenshot exactly the page we read back, at
  a fixed viewport and device scale, so the two can't drift.
- **Accuracy falls monotonically along each knob.** That is what the knob ranges were calibrated for in a pilot
  run (commit `a7e26d2`). Where it doesn't hold, the fit says so: the report shows "no clear break".
- **Temperature 0 answers are representative.** Each task is asked once; the staircase's many fresh tasks average
  out single-sample noise.
- **The text-only model stands in for "guessable without the image".** `needs_image` asks the blind model the
  question alone; if it gets it right, the task is dropped.

## 5. Capabilities and the task variation strategy (5 capabilities, 17 knobs)
| Capability | Real-world use | Knobs (each swept alone, others held at base) |
|---|---|---|
| Analog gauge reading | instrument panels, HMIs | minor divisions, label sparsity, needle-to-scale gap |
| Counting under clutter | shelf audits, inventory | target count, overlap, look-alike hue distance, item size |
| Arrow-diagram tracing | flowcharts, pipelines, service maps | boxes, **exact** number of crossing arrows, curvature, arrowhead size |
| Admin-screen table lookup | computer-use and browser agents | rows, look-alike order IDs, row guides (zebra, dividers) |
| Disabled-control detection | agents deciding what is clickable | disabled-button opacity, toolbar size, button style mix |

**How variation is made meaningful, not cosmetic:**
- **Five different visual skills.** Precise reading, counting with an attribute filter, topological tracing,
  dense-text grounding and state perception fail for different reasons, so a model's profile across them is
  informative.
- **Each knob is one named real-world failure mode** with 3 to 9 ordered levels (calibrated on a real pilot).
  Example: `crossings` places exactly k other arrows across the traced one, so "breaks at 5 crossings" is literal.
- **Scene content varies on every task.** Needle values, fruit layouts, graph topology, box names, order IDs,
  amounts and button labels are sampled from the seed. Questions name different targets.
- **Five themes** (light, dark, blueprint, sepia, industrial) vary the look. `look_invariant` checks the answer
  survives an opposite-luminance theme, so a theme never changes what is true.
- **Distractors are designed, not random:** look-alike fruit (same colour without a leaf, or a nearby hue with
  a leaf), order IDs sharing leading digits with the asked one, and arrows routed past (never under) other boxes.
- **No near-duplicates:** `not_duplicate` rejects a task whose perceptual hash is within 5 bits of an accepted
  task with the same answer.

## 6. Validation: why every answer is right
| Gate | What it checks |
|---|---|
| `rederive` | A second, independent solver reads only the rendered page (DOM geometry, computed colours, text, visibility) and must reach the same answer. It never sees the spec. |
| `legibility` | Pixel-size, contrast and occlusion floors (listed in §4). |
| `unambiguous` | The right answer is separated from the nearest wrong one (e.g. the needle sits on a tick, and the arrow tip is > 12 px from any other box). |
| `needs_image` | A text-only model given only the question must not get it right. |
| `look_invariant` | The same scene re-rendered in an opposite-luminance theme gives the same answer. |
| `not_duplicate` | The perceptual hash is far from every accepted task with the same answer. |

Every rejection is logged with its reason in `results/<run>/rejections.jsonl`; per-gate counts are in
`gates_report.json`. Full evidence (test log, execution metrics, mutation test, failure cases, manual fixes) is
in [`docs/VALIDATION.md`](VALIDATION.md). In short:
- **Mutation test (`make mutate`):** 19 realistic generator bugs are planted (off-by-one answers, a needle drawn
  on the wrong tick, reversed arrows, the answer read from the neighbouring row, a disabled button drawn as
  enabled, the answer leaked into the question, a theme that changes the layout, an ignored seed). **All 19 are
  caught**, each by the gate designed for it, while unmutated generators pass.
- **Re-checking without a key (`acuity rescore`):** for any run, recompute every answer key from its spec, check
  every image against its recorded hash, find every model answer in the cache, re-score it, and refit every
  staircase. The real run passes all five checks (340/340 answer keys, 340/340 images, 340/340 cached replies,
  340/340 scores, 17/17 thresholds), and so does the Flash spot check.
- **Byte-identical replay (`make reproduce`):** re-renders and re-runs the whole pipeline from the cache and
  compares every output file's hash with `manifest.json`.
- **95 automated tests**, including scorer edge cases, staircase recovery of known thresholds, and capability
  invariants.

## 7. Findings: model strengths and weaknesses
Real run, `results/real/` (seed 2026, 20 trials per knob, 340 answers, every one cached and re-checked by
`acuity rescore`). Gemini 3.5 Flash-Lite was swept on all 17 knobs. Gemma 4 was attempted in the same run, but
Google returned 503 "high demand" on every retry, so it was dropped at its first knob (recorded in `run.json`).
Gemini 3.8 Flash got a one-knob spot check (`results/flash/`), because its free tier allows about 20 requests a
day.

| Capability | Knob | Flash-Lite result | Correct |
|---|---|---|---|
| Gauge | minor divisions | breaks at **46** minor divisions (90% CI 26–80) | 11/20 |
| Gauge | label sparsity | breaks at a label every **4** major ticks (CI 2–9) | 11/20 |
| Gauge | needle gap | robust: breaks only at a **92 px** gap (CI 80–113) | 12/20 |
| Counting | target count | breaks at **4** items (CI 3.4–4.5) | 9/20 |
| Counting | overlap | breaks almost at once (**1%** overlap) | 7/20 |
| Counting | look-alike hue | breaks with look-alikes still **140°** of hue away | 9/20 |
| Counting | item size | **fails at the easiest level** (40 px items) | 3/20 |
| Arrows | boxes | **no break** up to 20 boxes | 13/20 |
| Arrows | crossings | breaks at about **5** crossing arrows (CI 1.7–7) | 12/20 |
| Arrows | curvature | no clear break (70% correct overall) | 14/20 |
| Arrows | arrowhead size | no clear break (85% correct, down to 5 px heads) | 17/20 |
| Table lookup | rows | **no break** up to 25 rows | 20/20 |
| Table lookup | look-alike IDs | **no break** with IDs sharing 4 leading digits | 20/20 |
| Table lookup | row guides | **no break** with zebra stripes and dividers removed | 20/20 |
| Disabled control | disabled opacity | breaks at **0.80** opacity (CI 0.74–0.86), close to looking enabled | 12/20 |
| Disabled control | toolbar size | no clear break (19 of 20 correct, up to 10 buttons) | 19/20 |
| Disabled control | button style mix | no clear break (75% correct) | 15/20 |

**Spot check, Gemini 3.8 Flash** (gauge, minor divisions, 18 trials): breaks at **70** minor divisions (90% CI
50–93), against 46 for Flash-Lite. The larger model reads finer dials, as expected, and the same exam measures
by how much.

**What this says about Flash-Lite:**
- **Strong: reading text on screens.** It never misread a table row (60 of 60), even with 25 rows, order IDs
  that share their first four digits, and no row guides at all. For a browser agent reading an admin console,
  text grounding is not the bottleneck.
- **Strong: seeing which control is disabled.** It still picks the disabled button at 0.8 opacity, close to the
  point where a person would also start to hesitate, and toolbar size barely matters.
- **Strong: tracing one connection** through a large diagram (20 boxes) and through curved arrows with small
  heads. It weakens only when about five other arrows cross the traced one, and then it jumps tracks: **14 of
  its 24 wrong answers name the box that a crossing arrow points to.**
- **Moderate: precise analog reading.** It reads a gauge reliably only up to about 40–50 minor divisions and
  needs labels on most major ticks; the needle-to-scale gap barely matters. Its misreadings are near misses:
  11 of 26 are one minor tick off and 12 are values between two ticks, so it estimates rather than counts ticks.
- **Weak: counting with a condition.** It breaks at about 4 items, and fails even at the largest item size. The
  cause is not small objects: **48 of its 52 wrong counts were over-counts, and 33 were exactly the targets plus
  the same-colour fruit without a leaf.** It counts by colour and ignores the "has a green leaf" condition. This
  is an attribute-binding failure that one accuracy number would hide.

**How the mistakes are named.** `acuity/diagnose.py` compares each wrong answer with the scene spec after the
fact and gives it one label: for counting, whether the count equals the targets plus the leafless or the
look-alike fruit; for arrows, whether the answer is the target of an arrow that geometrically crosses the traced
one; for gauges, how many ticks off; for tables, whether it read the row above or below; for buttons, whether it
picked a neighbour, the primary or a ghost button. This is analysis only; it never affects scoring. Each report
lists the most common mistake per capability and writes `report/findings.md`.

**Testing other models.** Any model with an API runs without code changes: `--models openai:<id>` for any
OpenAI-compatible server (OpenAI, vLLM, LM Studio, llama.cpp), and `google:`, `openrouter:` or `ollama:` prefixes.

The mock demo (`results/mock-demo/`, labelled MOCK) shows the same machinery on simulated models with hidden
thresholds: the staircase's estimate lands on average 0.24 levels from the hidden breaking point, which lies
inside the 90% CI for 30 of 33 fitted knobs. Its numbers are not claims about any real model.

## 8. Models and tools used (declared)
**Evaluated models (free tiers only; ids are overridable in `.env`):**
| Name in Acuity | Model id | Provider | Role |
|---|---|---|---|
| `gemini-flash-lite` | `gemini-3.5-flash-lite` | Google AI Studio | full sweep of all 17 knobs (`results/real`); also the text-only model for the `needs_image` gate |
| `gemini-flash` | `gemini-3.8-flash` | Google AI Studio | one-knob spot check (`results/flash`; free tier allows about 20 requests a day) |
| `gemma-4` | `gemma-4-31b-it` | Google AI Studio | attempted; Google returned 503 "high demand", so it was dropped (recorded in `run.json`) |
| `qwen-vl-local` | `qwen2.5vl:7b` | Ollama, local | optional local run (`make local`) |
| `nemotron-or` | `nvidia/nemotron-3.5-super-vl:free` | OpenRouter | optional spot check (50 requests a day) |
| `mock-frontier`, `mock-small` | – | built in | offline simulators with hidden thresholds; MOCK |

No model writes, checks or grades any answer. Models are only the subjects being tested (and the blind
text-only baseline).

**Tools used to build Acuity:** Claude (Opus 5.5) in a claude.ai project, for design, planning and code written
in cloud sessions; Claude Code with Claude Opus 5.5 (correctness, statistics, real runs, review) and Claude
Sonnet 5.5 (generators, report polish); the frontend-design skill for the report's design. The prompts used are
in [`CLAUDE_CODE_PROMPTS.md`](CLAUDE_CODE_PROMPTS.md), and the repo contract every session followed is
[`CLAUDE.md`](../CLAUDE.md). A person reviewed and ran every step.

## 9. Reused components
- **Playwright + Chromium** (rendering and DOM read-back), **NumPy** (logistic fit), **Pillow** (images and
  perceptual hashes), **pytest** and **ruff**.
- **Methods:** the 1-up/1-down adaptive staircase and logistic psychometric fit from psychophysics (Levitt,
  1971); the bootstrap for confidence intervals; difference hashing (dHash) for near-duplicate detection; WCAG
  relative-luminance contrast for the legibility floors.
- **Design:** the Snellen chart's letter rows for the report's hero; the Okabe-Ito colour-blind-safe palette;
  the Atkinson Hyperlegible typeface (Braille Institute), loaded from Google Fonts with a system fallback.
- No external datasets or images. Every image is generated.

## 10. Honest limits
- Free tiers only, so one real model has full curves. Gemini Flash gets a one-knob spot check rather than full
  curves, and Gemma 4 was dropped after repeated Google 503 errors. A rerun of the same command resumes from the
  cache, so more models can be added without repeating any call.
- Thresholds from about 20 trials have wide confidence intervals, which the report shows.
- **Byte-identical replay (`make reproduce`) holds only inside the Docker image or on the machine that made the
  run**, because Chromium builds and fonts differ between operating systems, and the cache is keyed by the exact
  image bytes. The committed real and Flash runs were made on Windows, so a Linux or Docker re-render produces
  different PNGs, misses the cache and stops early. To check those runs anywhere, use `make rescore`: it
  verifies them from the saved images and the cache without re-rendering. The mock demo was generated inside
  the Docker image, so `make reproduce` passes there.

## 11. Engineering
Python 3.10+, 95 tests, a Dockerfile (default command: the 1-minute offline demo plus `rescore`), GitHub
Actions CI (regenerate a sample and replay it with no keys) and a Makefile (`ui`, `quick`, `test`, `demo`, `mutate`,
`rescore`, `reproduce`, `real`, `docker-quick`, `docker-ui`). The repo contract is in `CLAUDE.md`.

**The local app (`acuity ui`).** A standard-library HTTP server (`acuity/ui/server.py`, no new dependencies) and a
plain HTML/CSS/JS front end. It never computes results itself: runs are started as `acuity run` / `acuity rescore`
subprocesses, and every screen reads the same files under `results/` that the CLI and the static report read, so
the app and the CLI cannot disagree. While a run is going, the runner prints one JSON event per task batch, trial
and finished staircase (`ACUITY_EVENTS=1`), which the Live screen draws as it arrives. One job runs at a time, the
committed runs (`real`, `flash`, `mock-demo`, ...) cannot be overwritten from the app, keys are written only to the
git-ignored `.env` and only after the provider accepts them (the app lists the provider's models with the key
first), it listens on 127.0.0.1 by default and refuses writes from other sites.

**Your own model (`acuity/models/custom.py`).** Three adapters put a model someone built through the same path as
the hosted ones: `python:<file or module>` calls `predict(image, question)` in-process; `hf:<id or folder>` runs
local weights with the transformers `image-text-to-text` pipeline (optional extra `acuity[hf]`); `http:<url>`
POSTs `{"image": <base64 PNG>, "question", "prompt"}` and reads `{"answer"}` or plain text. Local servers are two
more providers: `ollama:<tag>` and `local:<id>` (any OpenAI-compatible server on this computer). All of them go
through `VisionModel.ask`, so every reply is cached and replayable and scored by the same strict scorer. The cache
key carries a version (the file hash for `python:`, `ACUITY_MODEL_VERSION` otherwise) so a retrained model is not
answered from old replies. Own-code adapters make one attempt per call: a bug or a stopped server surfaces at once
with the model's own error, instead of after the hosted-API backoff. `acuity try --model ...` (and "Test with a
sample task" in the app) renders one task, asks the model and shows the raw reply, how the scorer read it and the
code-computed answer. If no Gemini key is set (a fully local evaluation), the text-only `needs_image` gate is asked
of a text-capable model under test, else the offline stand-in; `run.json` records which (`blind_model`).
