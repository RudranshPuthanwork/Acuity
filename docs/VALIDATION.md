# Validation evidence

Everything here can be regenerated from the repo with no API key. Logs are in [`results/logs/`](../results/logs).

## 1. Test suite
`make test` runs 95 unit and integration tests. Log from the pinned Docker image:
[`results/logs/test_log.txt`](../results/logs/test_log.txt).

| Test file | What it pins |
|---|---|
| `test_ui.py` | the local app's API: committed runs listed and labelled MOCK or real, task views carry all six gate results, files cannot be read outside `results/`, run names and inputs are checked, cross-site writes are refused; a provider key is saved only after it lists models, and is shown masked |
| `test_custom_models.py` | your own model: the `python:` example answers and is cached and replayed, an edited file is asked again, a broken model fails at once with its own error, the `http:` request format, the `hf:` pipeline call |
| `test_scorer.py` | strict answer parsing: JSON, bare numbers, code fences, hedges such as "40 or 45" scored wrong, tolerance edges, option labels |
| `test_capabilities.py` | hand-checked answers for each capability; the independent solver agrees in every theme; every level of every knob, including the hardest, can produce a task that passes all gates; same seed gives the same bytes; a hand-broken spec fails `rederive`; the crossings knob is exact; exactly one button is disabled |
| `test_staircase.py` | the logistic fit and the staircase recover known thresholds from simulated observers; never-failing models report no threshold; the knob filter |
| `test_models.py` | the response cache prevents a second call; replay mode never calls a provider; timeouts are retried; a failing model is skipped without stopping the run; an inline comment in `.env` is not read as a key |
| `test_mutation.py` | planted bugs are caught by their designed gate |
| `test_rescore.py` | refitting a saved staircase gives exactly what the live staircase reported |
| `test_diagnose.py` | mistake labels on constructed wrong answers (leafless fruit counted, one tick off, neighbouring row, start box); any `provider:model` name resolves and sends the image |

## 2. Mutation test: do the gates catch real bugs?
`make mutate` plants 19 realistic generator bugs, generates 8 tasks with each, and checks that the gate designed
for that bug rejects them. **19 of 19 are caught.** Unmutated controls are accepted at 88–100%, so the gates
discriminate rather than reject everything. Full table: [`results/mutation/mutation_report.md`](../results/mutation/mutation_report.md).

## 3. Re-checking results without a key
`make rescore` (`acuity rescore --out <run>`) works on any operating system, without re-rendering:

| Check | Real run (`results/real`) | Mock demo (`results/mock-demo`) |
|---|---|---|
| answer keys recomputed from their specs by `answer()` | 340 / 340 | 493 / 493 |
| saved images match the hash recorded at validation | 340 / 340 | 493 / 493 |
| model replies found in `cache/responses.jsonl` under their key | 340 / 340 | mock models are not cached |
| replies re-parsed and re-scored to the same result | 340 / 340 | 683 / 683 |
| staircases refitted to the same status, threshold and CI | 17 / 17 | 34 / 34 |

The Gemini Flash spot check (`results/flash`) passes all five checks too (18 / 18 and 1 / 1).

`make reproduce` goes further: it re-renders and re-runs the whole pipeline from the cache and compares every
output file's SHA-256 with `manifest.json`. Inside the Docker image the mock demo reproduces all 706 output files
byte-identically ([`results/logs/docker_reproduce.txt`](../results/logs/docker_reproduce.txt)). It is
byte-identical only inside Docker or on the machine that made the run, because fonts and Chromium differ between
operating systems and the cache is keyed by exact image bytes. The real runs were made on Windows, which is why
`rescore` exists.

## 4. Execution metrics
| Run | Models | Candidates generated | Shipped (all 6 gates) | Model answers | Frontier tasks |
|---|---|---|---|---|---|
| `results/real` | Gemini 3.5 Flash-Lite (Gemma 4 dropped: 503) | 388 | 340 (88%) | 340 | 116 |
| `results/flash` | Gemini 3.8 Flash, one knob | 19 | 18 | 18 | 8 |
| `results/mock-demo` (MOCK) | 2 simulated models | 550 | 493 (90%) | 683 | 207 |

Every real answer is in `cache/responses.jsonl`; the final real run sent 79 new calls and took 261 from the cache
of the earlier, quota-interrupted attempt. Staircase accuracy on the mock demo, where the true breaking points
are known: the estimate is on average **0.24 levels** from the hidden threshold, and the hidden threshold lies
inside the 90% CI for **30 of 33** fitted knobs.

Rejections by gate (every rejection and its reason is in `rejections.jsonl`):

| Gate | Real | Mock demo |
|---|---|---|
| `rederive` | 0 | 0 |
| `legibility` | 29 | 43 |
| `unambiguous` | 0 | 0 |
| `needs_image` | 20 | 12 |
| `look_invariant` | 0 | 0 |
| `not_duplicate` | 0 | 2 |

`rederive` firing 0 times on clean generators is expected: the mutation test shows it fires on every planted
answer bug. `legibility` rejections are mostly dense arrow diagrams whose labels or arrowheads would fall under
the floor; `needs_image` rejections are questions the text-only model guessed.

Wall-clock times on a cloud Linux machine: `make quick` about 1 minute; Docker default command (quick demo plus
rescore) 57 seconds; test suite 74 seconds in Docker; `make demo`, `make mutate` and `make reproduce` together inside Docker 8 minutes 19 seconds.

## 5. Failure cases
- **Model failures** (the point of the exercise) are in each report's *Failures at the edge* gallery and in
  `frontier/frontier.jsonl`: validated tasks every model got wrong. The real run has 116 such tasks.
- **Notable real failure:** on counting, 48 of Flash-Lite's 52 wrong answers were over-counts, and 33 equal the
  targets plus the same-colour fruit without a leaf. The model counts by colour and ignores the leaf condition.
- **Tasks the pipeline refused** are in `rejections.jsonl`. In the real run, 29 arrow diagrams failed legibility
  (an arrowhead or label under its floor) and 20 tasks failed `needs_image` (the text-only model guessed the
  answer, so the task was dropped as guessable).
- **Provider failures** are recorded, not hidden: `run.json` lists `dropped_models` with the provider's error
  (Gemma 4's 503 errors in the real run; Flash-Lite's daily quota in an earlier attempt, which a rerun resumed from
  the cache).

## 6. Manual fixes made during development
Every fix below was found by a test, a gate, the mutation test, a pilot run or by looking at the images, and
each one shipped with a test or a mutant.

| Problem found | How it was found | Fix |
|---|---|---|
| Occlusion was over-estimated: points outside a fruit's shape counted as hidden | looking at accepted counting images | sample visibility only inside the shape, with `elementsFromPoint` |
| Duplicate detection rejected valid tasks | low acceptance in the first demo | compare only tasks with the same answer, using a 256-bit dHash and a 5-bit threshold |
| A theme that moved the needle was not caught | the mutation test (`gauge_theme_leaks_into_layout`) | `look_invariant` re-renders in the opposite-luminance theme |
| Traced arrows could pass under other boxes | looking at arrow diagrams | route every arrow clear of third boxes; drop reciprocal pairs that overlapped |
| The toolbar overflowed at 11 buttons | a failing legibility check | cap `n_buttons` at 10 and tighten padding |
| Knob ranges were too easy or too hard for real models | the Flash-Lite pilot (`results/pilot`) | recalibrated ranges and base levels (commit `a7e26d2`) |
| One provider's 429/503 errors crashed the whole run | a real Gemma run | retries with back-off, then the model is dropped and recorded; reruns resume from the cache |
| Running several Chromium jobs at once ran out of memory | local runs | run jobs one at a time; one shared browser per process |
| Replaying a real run without a key refused to start | checking `make reproduce` on the real run | replay mode no longer requires the key; a cache miss marks where the original run stopped |
| Manifests written on Windows used backslash paths | checking the real run on Linux | write POSIX paths; read either |
| Byte-identical replay is impossible across operating systems (fonts differ) | checking the Windows-made real run on Linux | `acuity rescore` verifies a run without re-rendering |
| The output folder could not be a Docker bind mount | the Docker check | empty the folder instead of deleting it |
