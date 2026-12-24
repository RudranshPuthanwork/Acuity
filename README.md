# Acuity: an eye exam for vision models

> Other benchmarks tell you a model scored 97%. Acuity tells you the exact point where it stops seeing.

![The Acuity report for the real run: an eye chart with a line where Gemini Flash-Lite stops seeing, next to the run numbers](docs/img/report-hero.png)

Acuity is a **visual task factory** (Innodata AI Hackathon, Challenge 02). It renders synthetic images whose answers
are **computed by code before the image exists**, and ships a task only if it passes **six independent validation
gates**. Then, instead of a fixed easy/medium/hard set that frontier models ace, it runs an **adaptive staircase**
(the method optometrists use) on one difficulty knob at a time, until each model drops to 50% correct. That point
is the model's *prescription*, for example "reads an analog gauge reliably up to 150 divisions, and fails once the
needle stops 40 px short of the scale".

**See it without installing anything:** open [`results/real/report/index.html`](results/real/report/index.html) (real model) or [`results/mock-demo/report/index.html`](results/mock-demo/report/index.html) (simulated)
in a browser (download the repo first, so the report can load its images).

## Setup
You need Python 3.10 or newer and git. Nothing else, and no API key: every demo runs on offline mock models, and
the real results are re-checked from cached replies. Playwright downloads its own Chromium (about 150 MB), which
Acuity uses to draw every task and read it back.

**macOS or Linux**
```bash
git clone https://github.com/RudranshPuthanwork/Acuity.git && cd Acuity
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m playwright install chromium        # on Linux, add --with-deps if Chromium will not start
acuity ui                                    # the app, at http://127.0.0.1:8765
```

**Windows (PowerShell)**
```powershell
git clone https://github.com/RudranshPuthanwork/Acuity.git; cd Acuity
py -m venv .venv; .venv\Scripts\activate
pip install -e ".[dev]"
python -m playwright install chromium
acuity ui
```

**Docker** (pinned Chromium and fonts, nothing installed on your machine)
```bash
docker build -t acuity .
docker run --rm -v "$PWD/results/quick:/app/results/quick" acuity     # 1-minute demo + rescore of the real run
docker run --rm -p 127.0.0.1:8765:8765 acuity acuity ui --host 0.0.0.0 --no-browser    # the app
```

Inside Docker, a model server on your computer is at `http://host.docker.internal:<port>`, not `localhost`.

**Check that it works** (each step is offline):

| Step | Command | What you should see |
|---|---|---|
| 1 | `acuity try --model python:examples/my_model.py` | one gauge task: `answer: 3.0 -> WRONG` (the template model answers 0) |
| 2 | `acuity rescore --out results/real` | `340/340` on four checks, `thresholds match 17/17`, `RESCORED: every check passed` |
| 3 | `make quick` (or the `acuity run` line it wraps in the `Makefile`) | a mock run in about a minute, report at `results/quick/report/index.html` |
| 4 | `make test` | 97 tests pass |
| 5 | `make mutate` | `19/19 mutants caught` in about a minute and a half |

**Plug in a model.** In the app: **Models and keys**. On the command line, name it with `--models`:

| Model | Name it | Setup |
|---|---|---|
| Your own Python code | `python:path/to/my_model.py` | define `predict(image, question) -> str` (template: [`examples/my_model.py`](examples/my_model.py)) |
| Your own weights | `hf:./checkpoints/my-vlm` or `hf:<org>/<model>` | `pip install -e ".[hf]"` |
| Your own server | `http:http://127.0.0.1:9000/predict` | POST `{"image": <base64 PNG>, "question", "prompt"}`, reply `{"answer": ...}` |
| Ollama | `ollama:qwen2.5vl:7b` | install Ollama, then `ollama pull qwen2.5vl:7b` |
| LM Studio, vLLM, llama.cpp | `local:<model id>` | start its server; address in `ACUITY_LOCAL_BASE_URL` (default `http://localhost:1234/v1`) |
| Gemini, Gemma | `gemini-flash-lite`, or `google:<model id>` | `GEMINI_API_KEY` (free at aistudio.google.com/apikey) |
| OpenAI or a hosted OpenAI-compatible API | `openai:<model id>` | `OPENAI_API_KEY`, optional `ACUITY_OPENAI_BASE_URL` |
| OpenRouter | `openrouter:<model id>` | `OPENROUTER_API_KEY` |

Then:
```bash
acuity try --model python:examples/my_model.py                     # one sample task: reply, how it was read, right or wrong
acuity run --models python:examples/my_model.py --out results/mine # the full eye exam; report in results/mine/report/
```
Every reply is cached in `cache/responses.jsonl`, so a stopped run resumes and anyone can re-score it with no key.

**Keys for hosted models:** copy `.env.example` to `.env` and add a free `GEMINI_API_KEY`
(https://aistudio.google.com/apikey), or paste the key in the app under **Models and keys**, where it is tested
before it is saved. `.env` is git-ignored. Local models need no key: start Ollama or LM Studio and pick it in the app.

**If something fails:** "Executable doesn't exist" means Chromium is missing, so run
`python -m playwright install chromium`. No `make` on Windows? Every target is one line in the `Makefile`, so run
that line directly. Port 8765 taken? Use `acuity ui --port 8780`.

## Test your own vision model
Built or fine-tuned a vision model? Find the exact difficulty at which it stops seeing, on your own machine,
before you deploy it. Three ways to plug it in, all cached, replayable and scored exactly like any other model:

| Your model is | Plug it in as | What Acuity calls |
|---|---|---|
| Python code | `python:path/to/my_model.py` (or `python:my_package.module`) | `predict(image, question) -> str`, `image` a PIL image |
| Weights on disk or on the Hugging Face Hub | `hf:./checkpoints/my-vlm` or `hf:<org>/<model>` | the transformers `image-text-to-text` pipeline (`pip install "acuity[hf]"`) |
| A server, in any language | `http:http://127.0.0.1:9000/predict` | `POST {"image": "<base64 PNG>", "question": "...", "prompt": "..."}`, returns `{"answer": ...}` or plain text |

```bash
acuity try --model python:examples/my_model.py               # one sample task: the reply, how it was read, right or wrong
acuity run --models python:examples/my_model.py --out results/mine     # the full eye exam
python examples/http_model_server.py & acuity try --model http:http://127.0.0.1:9000/predict
```
[`examples/my_model.py`](examples/my_model.py) is a template (a naive baseline until you put your model in it) and
[`examples/http_model_server.py`](examples/http_model_server.py) serves it over HTTP. In the app, **Models and
keys > Your own model** does the same with a "Test with a sample task" button. Models already served locally work
too: `ollama:qwen2.5vl:7b` (Ollama) and `local:<model id>` (LM Studio, vLLM, llama.cpp, any OpenAI-compatible
server on this computer, `ACUITY_LOCAL_BASE_URL`). Replies are cached by the file's hash for `python:`, and by
`ACUITY_MODEL_VERSION` for `hf:` and `http:`, so a retrained model is asked again rather than replayed.

## Open the app
```bash
make install && acuity ui        # or: make ui. Opens http://127.0.0.1:8765
make docker-ui                   # the same app inside the pinned Docker image, at http://127.0.0.1:8765
```
A local web app on top of the same pipeline, so nothing it shows can disagree with the CLI:
- **Overview**: the real run's breaking points at a glance, recent runs, and one click for the offline demo or a
  no-key rescore.
- **Models and keys**: plug in your own model (Python file, weights, HTTP endpoint) and test it on one sample task;
  connect a local model (Ollama, LM Studio, vLLM, llama.cpp) with no key; or paste a key for Google AI Studio,
  OpenAI or OpenRouter, which is tested by loading the provider's model list and saved to `.env` only if it works.
- **New evaluation**: pick models, capabilities and knobs; see how many API calls it costs.
- **Live**: every staircase draws as it runs, next to the task the model was just shown and whether it got it right.
- **Runs and Compare**: every run on this machine; tick two to compare models knob by knob on paired tasks.
- **Run pages**: prescriptions with confidence intervals and findings; every task with its six gate results and
  the model's answer, its named mistake, the frontier set, and the full static report.
- **Explorer**: turn any knob level by level and see the exact image, question and code-computed answer.

![Models and keys: your own model, tested on one sample task](docs/img/app-settings.png)

![The Overview screen: where Gemini Flash-Lite stops seeing, knob by knob](docs/img/app-home.png)

![The Live screen: one staircase per model and knob drawing as it runs, next to the current task](docs/img/app-live.png)

## Put a live demo online
`acuity ui --public` hosts the app for anyone to open. Visitors can read the committed runs, use the explorer, rescore a
run and evaluate the offline mock models, one job at a time. Plugging in models and saving keys are refused by the
server, because they would run a visitor's code or store a key on it. It listens on `0.0.0.0:$PORT`. Do not host plain
`acuity ui` on a public address.

It fits in 512 MB of memory. On [Railway](https://railway.com) (free plan, no card):
1. **New Project > Deploy from GitHub repo**, and pick this repo. Railway builds the `Dockerfile`.
2. In the service's **Settings > Deploy**, set **Custom Start Command** to `acuity ui --public`, and redeploy.
3. In **Settings > Networking**, press **Generate Domain**.

Add no API keys. A free service sleeps when idle, so the first visit takes a little longer, and visitors' runs are
cleared whenever it restarts.

## What we found on real models
Gemini 3.5 Flash-Lite on all 17 knobs, 20 trials each, every answer cached and re-checkable with no key
([`results/real/`](results/real); full table in [`docs/TECHNICAL.md`](docs/TECHNICAL.md#7-findings-model-strengths-and-weaknesses)):
- **Reads screens well.** It never misread a table row (60 of 60), even with 25 rows, order IDs sharing their
  first four digits, and no row guides. It still spots a disabled button at 0.8 opacity.
- **Traces diagrams well.** No break up to 20 boxes; it weakens only once about 5 other arrows cross the one it
  follows, and then 14 of its 24 wrong answers name the box a *crossing* arrow points to: it jumps tracks.
- **Reads gauges only up to about 46 minor divisions.** Gemini 3.8 Flash, in a one-knob spot check, reaches 70.
  Most of Flash-Lite's misreadings are one tick off (11) or a value between two ticks (12).
- **Fails at counting with a condition.** It breaks at about 4 items, even at the largest item size. 48 of its 52
  wrong counts were over-counts, and 33 were exactly the targets plus the same-colour fruit *without* a leaf: it
  counts by colour and ignores the "has a green leaf" condition. One accuracy number would hide that.

Every report opens with these findings, written from the run's own numbers (also saved as
`report/findings.md`): where each model holds up, where it breaks early, and the most common named mistake per
capability.

## Any hosted model
Any model with an API, without editing code: `--models <provider>:<model id>`.
```bash
OPENAI_API_KEY=... acuity run --models openai:gpt-5-mini --out results/mine           # OpenAI
acuity run --models local:my-vlm --out results/mine                # LM Studio, vLLM, llama.cpp on this computer
acuity run --models google:gemini-3.8-pro,ollama:llava:13b --out results/compare    # several at once, paired tasks
acuity run --models openai:gpt-5-mini --capabilities screen_table,screen_state --out results/agent   # just the agent skills
```
Providers: `openai` (any OpenAI-compatible server), `google` (`GEMINI_API_KEY`), `openrouter`
(`OPENROUTER_API_KEY`), `ollama` (local). `acuity models` lists the built-in names and what each one needs.
Every model that reaches a level sees the same task, so comparisons are paired. Replies are cached, so an
interrupted run resumes where it stopped.

## Run it (no API key needed)
```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
make install     # the package, test deps and Playwright's Chromium
make ui          # the local app: runs, live progress, reports, explorer
make quick       # 2 capabilities on offline mock models in about a minute -> results/quick/report/index.html
make demo        # all 5 capabilities, 17 knobs -> results/mock-demo/report/index.html
make test        # 97 unit and integration tests
make rescore     # re-check the committed real run: answer keys, images, cached replies, scores, fits
make mutate      # plant 19 generator bugs and show each one is caught by its gate
make reproduce   # replay a run from the cache with no key; every output file must be byte-identical
```
**With Docker** (pinned Chromium and fonts, the same environment the committed demo was made in):
```bash
docker build -t acuity .
docker run --rm -v "$PWD/results/quick:/app/results/quick" acuity      # 1-minute demo + rescore, report in ./results/quick
docker run --rm acuity make test demo mutate reproduce                # the full check, about 15 minutes
```

**Check our real results without a key:** `make rescore` recomputes every answer key from its spec, checks every
image against its recorded hash, finds every model reply in the cache, re-scores it, and refits every staircase.

No `make` (for example on Windows)? Each target is one line in the [`Makefile`](Makefile), such as
`acuity run --seed 2026 --models mock-frontier,mock-small --out results/mock-demo`.

Real models (free tier): put `GEMINI_API_KEY` in `.env` (copy `.env.example`), then `make real`. Every response is
cached in `cache/responses.jsonl`, so anyone can re-score the real results offline with `ACUITY_REPLAY=1`.

## What the report shows
Each knob is a ruler from easiest to hardest. A dot marks the level where a model drops to 50%, with its 90%
bootstrap confidence interval behind it, and the right-hand column says it in words.

![Prescriptions for the analog gauge from the real run: three knobs, each with a break point and a confidence interval](docs/img/prescription-gauge.png)

<details>
<summary><b>Every capability, from easiest to hardest level</b> (real tasks from the Gemini Flash-Lite run, all six gates passed)</summary>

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
| Working solution and source code | this repo: `acuity/`, with a local app (`acuity ui`) and a CLI (`acuity run\|mutate\|report\|rescore\|reproduce\|sample\|models`) |
| Setup instructions | [Run it](#run-it-no-api-key-needed) above, natively or with Docker |
| Walkthrough video | linked on the submission page |
| Sample outputs and findings | [`results/real/`](results/real) (Gemini Flash-Lite), [`results/flash/`](results/flash) (Gemini Flash spot check) and [`results/mock-demo/`](results/mock-demo): report, tasks, images, thresholds, frontier set; findings above |
| Validation evidence | [`docs/VALIDATION.md`](docs/VALIDATION.md): test log, execution metrics, mutation test, rescore, failure cases, manual fixes |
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
- Free tiers only: Gemini Flash allows about 20 requests a day, so it gets a one-knob spot check, not full curves;
  Gemma 4 was dropped after repeated 503 errors.
- `make reproduce` is byte-identical only inside Docker or on the machine that made the run (fonts and Chromium
  differ between operating systems). The real runs were made on Windows; check them anywhere with `make rescore`.

Regenerate the README images from any run with `python scripts/readme_images.py results/<run>`.
