# Acuity: an eye exam for vision models

> Other benchmarks tell you a model scored 97%. Acuity tells you the exact point where it stops seeing.

Acuity is a **visual task factory** (Innodata AI Hackathon, Challenge 02). It generates synthetic images and
questions whose answers are **proven correct by code before the image exists**, checks every task with
**six independent gates**, and then, instead of a fixed easy/medium/hard benchmark that frontier models ace,
it runs an **adaptive staircase** (the method optometrists use) on one difficulty knob at a time to find the
level where each model drops to 50% correct. The output is a *vision prescription* per model, e.g.
"reads an analog gauge reliably down to 150 divisions; fails once the needle stops 40 px short of the scale".

## Quickstart (no API key needed)
```bash
make install
make test        # unit + integration tests
make demo        # full pipeline on offline mock models -> results/mock-demo/report/index.html
make mutate      # inject 19 generator bugs, show each one is caught
make reproduce   # replay from cache with no keys; every output file byte-identical
```
Real models (free tier): put `GEMINI_API_KEY` in `.env` (see `.env.example`), then `make real`.
Technical explanation: [`docs/TECHNICAL.md`](docs/TECHNICAL.md). Docker: `make docker-demo`. Build playbook for the remaining work: [`docs/CLAUDE_CODE_PROMPTS.md`](docs/CLAUDE_CODE_PROMPTS.md).

## How it works
1. **Spec**: a seeded generator writes a JSON scene spec (data + knob levels).
2. **Answer first**: ground truth computed from the spec in plain Python. No model writes answers.
3. **Render**: the spec becomes an SVG/HTML page in one of 5 themes, screenshotted by headless Chromium.
4. **Validate (6 gates)**, every rejection logged with its reason:
   | Gate | Check |
   |---|---|
   | `rederive` | an independent solver reads the rendered page's geometry, colours and text from the browser and must reach the same answer |
   | `legibility` | everything the question depends on meets pixel-size, contrast and visibility (occlusion) floors |
   | `unambiguous` | the right answer is separated from the nearest wrong one by more than the scoring tolerance |
   | `needs_image` | a text-only model given only the question must not get it right |
   | `look_invariant` | the same scene in an opposite-luminance theme yields the same answer |
   | `not_duplicate` | perceptual hash far from every accepted task with the same answer |
5. **Evaluate**: models answer in strict JSON; every response cached (`cache/responses.jsonl`).
6. **Search for the edge**: per model x capability x knob, a 1-up/1-down staircase over fresh validated tasks,
   then a logistic fit; the 50% point is the threshold, with a bootstrap 90% CI.
7. **Report**: prescriptions, curves, staircase traces, gate stats, mutation results, failure gallery,
   frontier-set export (`frontier/frontier.jsonl` + PNGs: tasks every model failed but code proved).

## Capabilities
| Capability | Real-world use | Knobs |
|---|---|---|
| Precise reading: analog gauge | instrument panels, HMIs, dashboards | divisions, label sparsity, needle gap |
| Counting under clutter | shelf audits, inventory, inspection | count, overlap, look-alike hue distance, item size |
| Connection tracing: directed diagrams | flowcharts, data pipelines, service maps | boxes, arrow crossings (exact), curvature, arrowhead size |
| Screen grounding: table lookup | computer-use / browser agents reading admin consoles | rows, look-alike order ids, row guides (zebra, dividers) |
| Screen grounding: disabled control | agents deciding what they can click | disabled-button opacity, toolbar size, button style mix |

## Proof links
| Claim | Evidence |
|---|---|
| Gates catch generator bugs | [`results/mutation/mutation_report.md`](results/mutation/mutation_report.md) |
| Gate statistics and rejection reasons | `results/*/gates_report.json`, `results/*/rejections.jsonl` |
| Thresholds with confidence intervals | `results/*/thresholds.json` |
| Byte-identical reruns | `make reproduce` vs `results/*/manifest.json` |
| Scorer handles messy replies | [`tests/test_scorer.py`](tests/test_scorer.py) |
| Staircase recovers known thresholds | [`tests/test_staircase.py`](tests/test_staircase.py) |

## Honest limits
- Results in `results/mock-demo` come from **simulated** models with hidden thresholds; they prove the pipeline,
  not model behaviour. Real-model results live in `results/real` once run.
- Byte-identical renders are guaranteed inside the Docker image (pinned Chromium and fonts).
