# Claude Code playbook: finishing Acuity solo

All times are IST. Today is Sat 5 Dec. **Feature freeze is Sat 20:00. Submit Sun 6 Dec by 13:00** (registration
closes about 16:25).

**How to run each step.** Start Claude Code in the repo with the model named, e.g. `claude --model claude-opus-5-5`
or `claude --model claude-sonnet-5-5`. You can also switch inside a session with `/model`. Paste the prompt as-is.
Every prompt tells Claude to read `CLAUDE.md` first: that file is the contract that keeps sessions consistent.

**Which model for what.**
- **Opus 5.5** (`claude-opus-5-5`): anything touching correctness, such as solvers, gates, statistics, the real
  runs, and the final judge review. Mistakes there cost the 25% Accuracy & Validation score.
- **Sonnet 5.5** (`claude-sonnet-5-5`): generators that follow an existing pattern, plus the report, deck and
  video text. It is faster, and the pattern is already set.

**Running steps in parallel.** Steps marked ∥ can run at the same time in separate terminals. Give each its own
worktree so they never edit the same files:
`git worktree add ../acuity-arrows -b feat/arrows` → `cd ../acuity-arrows && claude --model claude-sonnet-5-5`.
Merge each branch when its acceptance checks pass.

**Rules for every session** (already in CLAUDE.md, repeated because they carry the score): never weaken a gate,
never let a model write an answer, keep `rederive()` independent of `spec.data`, never delete `cache/`, and
label mock results MOCK.

---

## Step 0: setup (you, no Claude), Sat 09:00, 20 min
```bash
git clone https://github.com/RudranshPuthanwork/acuity && cd acuity
python -m venv .venv && source .venv/bin/activate
make install && make test && make demo      # should end with "report: results/mock-demo/report/index.html"
cp .env.example .env                        # paste GEMINI_API_KEY from https://aistudio.google.com/apikey
# optional local model:  ollama pull qwen2.5vl:7b
# optional spot check:   OPENROUTER_API_KEY from https://openrouter.ai/keys
```
Open `results/mock-demo/report/index.html` in a browser so you know what the finished report looks like.

---

## Step 1: real-model hookup and pilot calibration. Opus 5.5, Sat 09:20–10:30
```
Read CLAUDE.md and README.md first. Then:

1. Run `acuity models --check`. Compare the Google model ids it lists against the defaults in
   acuity/models/__init__.py (gemini-flash, gemini-flash-lite, gemma-4). If an id is wrong, set the correct one
   in .env (ACUITY_GEMINI_FLASH_ID etc.) AND update the default in code. Check the current free-tier rate limit
   for each model on Google's docs and set the rpm in MODELS just under it.
2. Smoke test each real model on 3 tasks: write a tiny script (scripts/smoke_models.py) that builds one accepted
   task per capability with the Factory and calls model.ask(). Print the raw replies. If any provider's reply
   format breaks acuity/scorer.py, fix the PARSER (with a new test in tests/test_scorer.py), never the truth.
3. Pilot calibration, the most important part: for gemini-flash only, run
   `acuity run --models gemini-flash --trials 16 --reversals 6 --out results/pilot`. Read
   results/pilot/thresholds.json. For every knob whose status is "never_failed" (the model aces even the hardest
   level), extend that knob's range in the capability with harder levels that still pass legibility(): e.g.
   more gauge divisions on a larger radius, smaller label fonts down to the 10 px floor, more items. For any
   knob that is "never_passed", add easier levels. The goal is that every knob's breaking point lands INSIDE
   its range. Rerun the pilot after each change (the cache makes reruns free for unchanged tasks).
4. Keep `make test` and `make mutate` green. Commit with a message summarising the knob changes and why.

Acceptance: `acuity models --check` lists every id we use; results/pilot/thresholds.json shows gemini-flash
"converged" on at least 5 of 7 knobs; make test and make mutate pass.
```

---

## Step 2 ∥: capability 3, connection tracing (arrow diagrams). Sonnet 5.5, Sat 10:30–13:30 (worktree `feat/arrows`)
```
Read CLAUDE.md, then study acuity/capabilities/gauge.py and counting.py closely: copy their structure exactly.

Add acuity/capabilities/arrows.py: "Connection tracing: directed graph diagrams" (real world: flowcharts,
pipeline and network diagrams, org charts). Scene: N labelled boxes (short labels like "Auth", "Queue", "DB-2")
placed on a grid with jitter, and directed edges drawn as SVG paths with arrowheads (use <marker>).
Question: "Following the arrows, which box can be reached from <A> in exactly <k> steps?" OR simpler and more
robust: "Which box does the arrow leaving <A> point to?". Pick the single-answer form and make the answer a box
label (answer_type "choice"); add a choice scorer path that matches labels case-insensitively. Also add
"choices" to the question text so the needs_image gate is meaningful.

Knobs (level 0 easiest), each with 5–7 levels:
- n_nodes: 4 → 16
- crossings: target number of edge crossings, 0 → 8 (choose edges to hit it; compute crossings geometrically)
- curvature: straight → strongly curved cubic paths that pass near other boxes
- arrowhead_px: 12 → 5 (legibility floor 5 px)

Independent solver rederive(dom, question): read each edge path's endpoints from the DOM. The END point is where
the marker-end sits. Find the box whose bbox contains/touches each endpoint. Parse <A> from the question and
return the target box label. Do NOT read spec.data. Mark elements data-ac="box", "box-label", "edge" (put the
path's d attribute in attrs, so the solver can get its start and end points by parsing the path; handle M/L/C
commands).
Legibility: label font >= 10 px, arrowhead >= 5 px, boxes don't overlap, every edge endpoint lies within 3 px of
a box border, contrast >= 3.
Ambiguity: the arrow from <A> must be the only edge leaving A, and its end point must be > 12 px from every box
other than the target.

Register it in acuity/capabilities/__init__.py. Add "arrows" to the parametrized tests in
tests/test_capabilities.py. Add 3 mutants to acuity/mutation.py: arrow direction reversed in render (rederive),
answer names the source box (rederive), arrowhead 2 px (legibility). Update the mutation control loop to cover all
registered capabilities. Then run `acuity sample --capability arrows --knob crossings --level <max> --png a.png`
and LOOK at the image; adjust the layout until a person could answer it.

Acceptance: make test passes; `acuity mutate` reports all mutants caught (now 15/15); `acuity run
--capabilities arrows --trials 12` runs on mocks; the sample PNG at max crossings is readable by a person.
```

---

## Step 3 ∥: capability 4, screen grounding (app screens). Sonnet 5.5, Sat 10:30–14:00 (worktree `feat/screens`)
```
Read CLAUDE.md, then study acuity/capabilities/counting.py and gauge.py: copy their structure exactly.

Add acuity/capabilities/screens.py: "Screen grounding: admin app screens" (real world: computer-use and browser
agents. An agent that misreads a disabled button or the wrong table row takes the wrong action). This is the
capability that ties us to Innodata's agentic-AI evaluation work, so make it look like a REAL SaaS admin screen:
a sidebar, a header with a search box, a data table of users or orders (name, status pill, amount, date), and a
row of action buttons, some disabled (greyed, cursor not-allowed, aria-disabled).
Rendered as real HTML (not SVG) so it looks like a genuine app.

Question family (choose one per task with the rng):
 (a) "What is the <column> of <row identifier>?" (answer: a cell text, answer_type "text"/"number")
 (b) "Which of these buttons is currently disabled? Options: ..." (answer: a button label, "choice")
Knobs, 5–7 levels each:
- row_density: rows 5 → 40, row height 40 px → 22 px (floor: 11 px font)
- disabled_subtlety: disabled styling goes from obvious (opacity .35 + grey) to subtle (opacity .75, only the
  border colour differs). Floor: disabled vs enabled must still differ by >= 1.25 contrast ratio or an icon.
- label_similarity: row identifiers go from distinct names to near-duplicates ("Order #48213" vs "#48231")
- zebra_off: zebra striping and row dividers removed (row tracking harder)

Independent solver rederive(dom, question): read table cells from DOM text plus bounding boxes and find the row
by geometry (same y band), never by an id attribute that encodes the answer. For disabled buttons, decide by the
DOM's disabled/aria-disabled state AND computed opacity/colour, and the gate must check the two agree.
Mark elements data-ac="cell", "row", "button" etc. Legibility: font >= 11 px, row height >= 20 px, contrast >= 4.5
for text.

Register it; add it to the parametrized tests; add 3 mutants (wrong row's value as answer → rederive;
disabled button rendered enabled → rederive; 7 px font → legibility). Run `acuity sample` at the hardest level of
each knob and LOOK at every PNG.

Acceptance: make test passes; acuity mutate all caught; sample PNGs look like a real product screen.
```

---

## Step 4: merge and run all four capabilities on mocks. Opus 5.5, Sat 14:00–14:30
```
Read CLAUDE.md. Merge feat/arrows and feat/screens into main (resolve conflicts in capabilities/__init__.py,
mutation.py and tests by keeping both). Make the CLI default --capabilities include all registered
capabilities. Run make test, make mutate, make demo. Fix anything broken WITHOUT weakening any gate. Check that
the report renders all 4 capabilities and that the mutation table shows every mutant caught. Commit and push.
Acceptance: all green; results/mock-demo/report/index.html shows 4 capabilities and 13+ knobs.
```

---

## Step 5: the real runs. Opus 5.5, Sat 14:30–18:00 (mostly waiting; start it, then do Step 6)
```
Read CLAUDE.md. We now run the real free-tier models. Budget: about 1,500 requests/day per Google model;
we use under 500.

1. Run `acuity run --models gemini-flash,gemini-flash-lite,gemma-4 --trials 30 --reversals 8 --out results/real`
   in the background with nohup, logging to results/real.log. If it stops with QuotaExhausted or a crash, just
   rerun the same command: the cache skips finished calls. Watch the log; if the rate limiter is too slow or
   too fast for the actual limits, adjust rpm.
2. If OLLAMA is available, run qwen-vl-local into results/local. If OPENROUTER_API_KEY is set, run
   nemotron-or on the gauge capability only, with --trials 16 (50 requests/day limit).
3. Add a "cost per validated task" figure to run.json and the report: candidates rendered, gate rejections, API
   calls, wall time per accepted task, and $0 spent (free tiers). Add a combined report that merges
   results/real + results/local into one prescriptions table (one column per model).
4. Commit results/real (images, tasks.jsonl, trials.jsonl, thresholds.json, gates_report.json, rejections.jsonl,
   frontier/, manifest.json) AND cache/responses.jsonl. Then run `ACUITY_REPLAY=1 acuity reproduce --out
   results/real` and confirm it prints REPRODUCED with 0 API calls.

Acceptance: results/real/thresholds.json has all 3 Google models on every knob; make reproduce passes offline;
the report headline names the real models (no MOCK banner).
```

---

## Step 6 ∥: human audit and validity evidence. Opus 5.5, Sat 14:30–17:00
```
Read CLAUDE.md. Build the 40-task blind human audit that proves our hardest tasks are hard for models, not
unreadable for people.

1. `acuity audit --n 40 --out validation/`: sample 40 accepted tasks from the HARDEST two levels of every knob
   (stratified across capabilities), and write validation/audit.html: one task per screen, image + question +
   an input, NO answer shown, keyboard-driven, saving responses to localStorage and offering a CSV download
   (task_id, response, seconds). It must work offline from file://.
2. `acuity audit-score validation/human_audit.csv`: score the human answers with the same scorer, and write
   validation/human_audit_report.json and .md: human accuracy overall and per capability, with a Wilson 95% CI,
   compared with each model's accuracy on the same tasks (from cached trials, or run them if missing). Add a
   section to the report page.
3. Text-only baseline: run the blind model on every accepted task's question and report its accuracy vs
   chance in the report (gate 4 evidence at the batch level).

I (the human) will then take the audit myself, about 20 minutes. Acceptance: audit.html works offline; after I
upload the CSV, the report shows "Humans X% vs best model Y% on the hardest tasks".
```
**You:** take the audit (about 20 min), save `validation/human_audit.csv`, then run `acuity audit-score`.

---

## Step 7: report polish and hosting. Sonnet 5.5, Sat 17:00–19:30
```
Read CLAUDE.md, then open results/real/report/index.html in a browser (use Playwright to screenshot it at
1280px and 390px wide, and look at the screenshots). Make it read like a one-page product:
1. A hero section with ONE headline chart: thresholds of all models side by side per knob, normalised to
   0–100% of each knob's range (dot plot, one row per knob, one colour per model, CI whiskers), with the
   sentence "Other benchmarks tell you a model scored 97%. Acuity tells you the exact point where it stops
   seeing."
2. Plain-English prescriptions per model ("Gemini Flash reads a dial down to 150 divisions; loses count once
   items overlap by 25%").
3. Keep the validation section prominent: gates table, mutation table, human audit.
4. The failure gallery: show model answer vs truth; click to enlarge.
5. Mobile-friendly, works offline, no external JS. Keep colours colour-blind safe (Okabe-Ito already in use).
6. Add .github/workflows/pages.yml that publishes results/real/report (plus the images it references) to GitHub
   Pages, and put the live link at the top of README.md.

Acceptance: screenshots look polished at both widths; pages workflow green; README shows the live link.
```
(For Pages you must make the repo public: GitHub → Settings → General → Danger zone → Change visibility.)

---

## 20:00 feature freeze

---

## Step 8: hostile judge review. Opus 5.5, Sat 21:00–23:00
```
Act as the harshest judge of the Innodata Visual Task Factory challenge. Criteria: Working Implementation 25%,
Accuracy & Validation 25%, Meaningful Variation 20%, Originality & Engineering 15%, Practical Impact & Clarity
15%.
1. Clone the repo fresh into /tmp/judge and follow README.md exactly, as a stranger would. Note every step that
   fails or is unclear.
2. List every claim in README.md and the report. For each one, check it has a proof link and that the linked
   file actually shows it. Fix claims that are not backed up, or remove them.
3. Score us 1–10 on each criterion with specific reasons, then list the 5 highest-value fixes you can make in
   under 2 hours without new features, and make them (bug fixes, docs, clearer evidence, a failing test).
4. Run make test, make mutate, make reproduce one final time and paste the outputs into docs/VERIFY.md.
Acceptance: fresh clone works end to end; every README claim has a working proof link; docs/VERIFY.md exists.
```

---

## Step 9: deck and video script. Sonnet 5.5, Sun 09:00–10:30
```
Read README.md, results/real/thresholds.json, the report, validation/human_audit_report.md and
results/mutation/mutation_report.md. Write docs/DECK.md: slide-by-slide content for the organisers' template
(team, problem, idea, differentiation vs fixed-tier benchmarks, features, process flow, architecture,
tech stack, validation evidence, results with the real numbers, cost, impact for Innodata (frontier set =
evaluation and RLVR training data; screen grounding = agentic evaluation), and what's next). Then write
docs/VIDEO_SCRIPT.md for a 3-minute video: 0:00–0:20 problem ("models ace benchmarks, so benchmarks stop telling
labs anything"), 0:20–1:20 live staircase converging on Gemini (show the terminal log plus the trace chart),
1:20–2:00 validity proof (gates, 12+ caught mutants, human audit), 2:00–2:40 prescriptions + frontier set,
2:40–3:00 impact. Use only numbers that exist in the repo, and cite the file next to each one.
```
**You:** Sun 10:30–12:00, record the video and fill the deck template. Sun 12:00–13:00, submit the repo link,
video, deck and report link, then screenshot the confirmation.

---

## If you're behind (cut order)
1. Drop Step 3 (screens) before Step 2 (arrows). 2. Drop the Pages workflow (the report can be opened from the
repo). 3. Drop the OpenRouter spot check. **Never cut:** the gates, the mutation test, the human audit, the real
runs with cache, or `make reproduce`. Together they carry half the score.

## If Gemini aces everything (it might)
Run this in Opus 5.5: "Add a compound-stress mode to the staircase: after the single-knob sweeps, run a sweep
where two knobs move together (e.g. counting overlap + similarity, gauge divisions + needle_gap) and report the
2-D breaking boundary. If a knob still never fails at its hardest legible level, report 'no breaking point
within the legible range' honestly in the prescriptions; that is a finding, not a failure."
