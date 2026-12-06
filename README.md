# Acuity: an eye exam for vision models

> Other benchmarks tell you a model scored 97%. Acuity tells you the exact point where it stops seeing.

![The Acuity report: an eye chart with a line where each model stops seeing, next to the run's numbers](docs/img/report-hero.png)

Acuity is a **visual task factory** (Innodata AI Hackathon, Challenge 02). It renders synthetic images whose answers
are **computed by code before the image exists**, and ships a task only if it passes **six independent validation
gates**. Then, instead of a fixed easy/medium/hard set that frontier models ace, it runs an **adaptive staircase**
(the method optometrists use) on one difficulty knob at a time, until each model drops to 50% correct. That point
is the model's *prescription*, for example "reads an analog gauge reliably up to 150 divisions, and fails once the
needle stops 40 px short of the scale".

**See it without installing anything:** open [`results/mock-demo/report/index.html`](results/mock-demo/report/index.html)
in a browser (download the repo first, so the report can load its images).

## Run it (no API key needed)
```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
make install     # the package, test deps and Playwright's Chromium
make quick       # 2 capabilities on offline mock models in about a minute -> results/quick/report/index.html
make demo        # all 5 capabilities, 17 knobs -> results/mock-demo/report/index.html
make test        # 75 unit and integration tests
make mutate      # plant 19 generator bugs and show each one is caught by its gate
make reproduce   # replay a run from the cache with no key; every output file must be byte-identical
```
No `make` (for example on Windows)? Each target is one line in the [`Makefile`](Makefile), such as
`acuity run --seed 2026 --models mock-frontier,mock-small --out results/mock-demo`.

Real models (free tier): put `GEMINI_API_KEY` in `.env` (copy `.env.example`), then `make real`. Every response is
cached in `cache/responses.jsonl`, so anyone can re-score the real results offline with `ACUITY_REPLAY=1`.

## What the report shows
Each knob is a ruler from easiest to hardest. A dot marks the level where a model drops to 50%, with its 90%
bootstrap confidence interval behind it, and the right-hand column says it in words.

![Prescriptions for the analog gauge: two models, three knobs, each with a break point and a confidence interval](docs/img/prescription-gauge.png)

<details>
<summary><b>Every capability, from easiest to hardest level</b> (real tasks from the demo run, all six gates passed)</summary>

![Five rows of task images, each getting harder from left to right](docs/img/ladders.jpg)
</details>

## How it works
1. **Spec**: a seeded generator writes a JSON scene spec (data plus knob levels).
2. **Answer first**: the ground truth is computed from the spec in plain Python. No model ever writes an answer.
3. **Render**: the spec becomes an SVG/HTML page in one of 5 themes, screenshotted by headless Chromium.
4. **Validate (6 gates)**, with every rejection logged with its reason:
   | Gate | Check |
   |---|---|
   | `rederive` | an independent solver reads the rendered page's geometry, colours and text from the browser and must reach the same answer |
   | `legibility` | everything the question depends on meets pixel-size, contrast and visibility (occlusion) floors |
   | `unambiguous` | the right answer is separated from the nearest wrong one by more than the scoring tolerance |
   | `needs_image` | a text-only model given only the question must not get it right |
   | `look_invariant` | the same scene in an opposite-luminance theme yields the same answer |
   | `not_duplicate` | perceptual hash far from every accepted task with the same answer |
5. **Evaluate**: models answer in strict JSON, and every response is cached.
6. **Search for the edge**: per model, capability and knob, a 1-up/1-down staircase over fresh validated tasks,
   then a logistic fit. The 50% point is the threshold, with a bootstrap 90% CI.
7. **Report**: the eye chart, prescriptions, curves, staircase traces, gate statistics, mutation results, a
   failure gallery, and a frontier-set export (`frontier/frontier.jsonl` + PNGs: tasks every model failed but
   code proved).

## Capabilities
| Capability | Real-world use | Knobs |
|---|---|---|
| Precise reading: analog gauge | instrument panels, HMIs, dashboards | divisions, label sparsity, needle gap |
| Counting under clutter | shelf audits, inventory, inspection | count, overlap, look-alike hue distance, item size |
| Connection tracing: directed diagrams | flowcharts, data pipelines, service maps | boxes, arrow crossings (exact), curvature, arrowhead size |
| Screen grounding: table lookup | computer-use and browser agents reading admin consoles | rows, look-alike order ids, row guides (zebra, dividers) |
| Screen grounding: disabled control | agents deciding what they can click | disabled-button opacity, toolbar size, button style mix |

## Where to find each submission item
| Required | Where |
|---|---|
| Working solution and source code | this repo: `acuity/` (CLI `acuity run\|mutate\|report\|reproduce\|sample\|models`) |
| Setup instructions | [Run it](#run-it-no-api-key-needed) above; `Dockerfile` for a pinned environment |
| Sample outputs | [`results/mock-demo/`](results/mock-demo) (report, tasks, images, thresholds, frontier set); real-model runs in `results/real/` |
| Validation evidence | [`results/mutation/mutation_report.md`](results/mutation/mutation_report.md), `results/*/gates_report.json`, `results/*/rejections.jsonl`, [`tests/`](tests) |
| Technical explanation | [`docs/TECHNICAL.md`](docs/TECHNICAL.md) |

## Proof links
| Claim | Evidence |
|---|---|
| Gates catch generator bugs (19 of 19) | [`results/mutation/mutation_report.md`](results/mutation/mutation_report.md) |
| Gate statistics and rejection reasons | `results/*/gates_report.json`, `results/*/rejections.jsonl` |
| Thresholds with confidence intervals | `results/*/thresholds.json` |
| Byte-identical reruns | `make reproduce` against `results/*/manifest.json` |
| Scorer handles messy replies | [`tests/test_scorer.py`](tests/test_scorer.py) |
| Staircase recovers known thresholds | [`tests/test_staircase.py`](tests/test_staircase.py) |

## Honest limits
- Results in `results/mock-demo` come from **simulated** models with hidden thresholds. They prove the pipeline,
  not model behaviour. Real-model results live in `results/real`.
- Free tiers only: Gemini Flash allows about 20 requests a day, so it gets a one-knob spot check, not full curves.
- Byte-identical renders across machines are guaranteed inside the Docker image (pinned Chromium and fonts).

Regenerate the README images from any run with `python scripts/readme_images.py results/<run>`. The build
playbook used for this project is in [`docs/CLAUDE_CODE_PROMPTS.md`](docs/CLAUDE_CODE_PROMPTS.md).
