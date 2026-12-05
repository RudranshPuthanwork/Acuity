# Acuity: step-by-step finishing guide (solo, Claude Code)

Times are IST, starting **Sat 5 Dec, 16:15**. **Feature freeze: Sat 23:00.** After that, only fixes, the
report polish and packaging. **Submit by Sun 6 Dec, 13:00.** Registration closes around 16:25 Sunday, which
leaves about 3 hours of buffer.

| When (IST) | Step | Who / model |
|---|---|---|
| Sat 16:15–16:45 | 0. Set up your machine and clone the repo | you |
| Sat 16:45–17:45 | 1. Real-model check + pilot calibration | Opus 5.5 |
| Sat 17:45–20:30 | 2 ∥ 3. Arrow diagrams and app screens, in parallel | Sonnet 5.5 ×2 |
| Sat 20:30–21:00 | 4. Merge, run all 4 capabilities on mocks | Opus 5.5 |
| Sat 21:00 → done | 5. Real runs in the background (resumable) | Opus 5.5 |
| Sat 21:00–22:30 | 6 ∥. Human audit tooling, then you take the audit (~20 min) | Opus 5.5 + you |
| **Sat 23:00** | **Feature freeze** | |
| Sun 07:30–09:30 | 7. Report polish with the Impeccable design skill | Sonnet 5.5 |
| Sun 09:30–10:30 | 8. Hostile-judge review from a fresh clone | Opus 5.5 |
| Sun 10:30–11:00 | 9. Deck + video script | Sonnet 5.5 |
| Sun 11:00–12:30 | Record the video, fill the deck template | you |
| Sun 12:30–13:00 | Submit, then screenshot the confirmation | you |

---

## Part A: one-time setup (Step 0, about 30 min)

### A1. What you need installed
Run each line to check. Install anything that's missing.
```bash
git --version          # any recent version
python3 --version      # needs 3.10 or newer
node --version         # needs 18 or newer (for Claude Code and the Impeccable installer)
make --version         # macOS: run `xcode-select --install` if missing. Linux: `sudo apt install make`
claude --version       # Claude Code. If missing: npm install -g @anthropic-ai/claude-code
```
**On Windows:** do everything inside **WSL2 Ubuntu**. Run `wsl --install` in PowerShell as admin, restart,
open "Ubuntu", then use the Linux commands here. Native Windows has no `make`, and the renderer is far less
predictable there.

### A2. Clone and install
```bash
git clone https://github.com/RudranshPuthanwork/Acuity.git
cd Acuity
python3 -m venv .venv
source .venv/bin/activate              # run this again in EVERY new terminal before working
pip install -e ".[dev]"
python -m playwright install chromium  # on Linux/WSL: python -m playwright install --with-deps chromium
```

### A3. Check that everything works offline (no keys needed)
```bash
make test        # expect: 41 passed  (about 1 minute)
make mutate      # expect: 12/12 mutants caught
make demo        # about 2 minutes. Ends with: report: results/mock-demo/report/index.html
```
Open the report: `open results/mock-demo/report/index.html` (macOS), `xdg-open ...` (Linux), or
`explorer.exe results/mock-demo/report/index.html` (WSL). This is what the finished report looks like, with
simulated "MOCK" models.

### A4. Get the free API key(s)
1. **Google AI Studio** (needed): go to https://aistudio.google.com/apikey, sign in, click **Create API key**,
   and copy it. No card is needed.
2. **OpenRouter** (optional spot check): go to https://openrouter.ai/keys and create a key.
3. **Ollama** (optional, a local model with no limits): install from https://ollama.com, then run
   `ollama pull qwen2.5vl:7b`. This needs about 6 GB of disk and 8 GB or more of RAM.

### A5. Create `.env`
```bash
cp .env.example .env
nano .env        # paste your key after GEMINI_API_KEY=   (save: Ctrl+O, Enter, then Ctrl+X)
acuity models --check   # gemini-flash, gemini-flash-lite, gemma-4 should show available=True
```
`.env` is git-ignored. Never commit it.

### A6. Install the Impeccable frontend design skill
Impeccable (by pbakaus, https://impeccable.style) is a Claude Code skill for design critique, audit and
polish. Install it into this repo, from the repo root:
```bash
npx impeccable skills install      # writes the skill into .claude/skills/
```
Another way to install it, from inside Claude Code: `/plugin marketplace add pbakaus/impeccable`.
Restart Claude Code afterwards. Then type `/impeccable` and press Enter. You should see its list of commands.
You only use it in Steps 6 and 7. Commands are typed as `/impeccable <command> <what>`, for example
`/impeccable critique the report page`.

### A7. How to start Claude Code with a specific model
```bash
cd Acuity && source .venv/bin/activate
claude --model claude-opus-5-5      # Opus 5.5:   correctness, statistics, real runs, reviews
claude --model claude-sonnet-5-5    # Sonnet 5.5: generators that follow a pattern, UI, deck
```
To switch models inside a running session, type `/model`. Paste each prompt below exactly as written.
Claude Code reads `CLAUDE.md` automatically. That file holds the rules, so every session follows the same
contract.

**Useful Claude Code habits**
- Press **Shift+Tab** to cycle permission modes. "Accept edits" saves you from clicking "allow" on every file.
- If a session goes off track, press **Esc** to stop it and tell it what to do instead.
- After each step's checks pass, commit and push:
  `git add -A && git commit -m "<step name>" && git push`.
- For long runs, ask Claude to start them with `nohup ... &` so they keep going if the session ends.

### A8. Parallel sessions with worktrees (Steps 2 and 3)
Each parallel session gets its own folder and branch, so they never edit the same files:
```bash
git worktree add ../acuity-arrows -b feat/arrows
git worktree add ../acuity-screens -b feat/screens
# terminal 1
cd ../acuity-arrows && python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]" && cp ../Acuity/.env . && claude --model claude-sonnet-5-5
# terminal 2
cd ../acuity-screens && python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]" && cp ../Acuity/.env . && claude --model claude-sonnet-5-5
```

---

## Part B: the prompts

Rules that carry the score are already in CLAUDE.md, and they're repeated here: never weaken a gate, never
let a model write an answer, keep `rederive()` independent of `spec.data`, never delete `cache/`, and label
mock results MOCK.

### Step 1: real-model check + pilot calibration. **Opus 5.5**, Sat 16:45–17:45
Terminal: `cd Acuity && source .venv/bin/activate && claude --model claude-opus-5-5`
```
Read CLAUDE.md and README.md first. Then:

1. Run `acuity models --check`. Compare the Google model ids it lists against the defaults in
   acuity/models/__init__.py (gemini-flash, gemini-flash-lite, gemma-4). If an id is wrong, set the correct one
   in .env (ACUITY_GEMINI_FLASH_ID etc.) AND update the default in code. Look up the current free-tier rate
   limits for each model on Google's docs and set each rpm in MODELS just under its limit.
2. Smoke test each real model on 3 tasks: write scripts/smoke_models.py that builds one accepted task per
   capability with the Factory and calls model.ask(). Print the raw replies. If a provider's reply format
   breaks acuity/scorer.py, fix the PARSER and add a test in tests/test_scorer.py. Never change the truth.
3. Pilot calibration, the most important part: for gemini-flash only, run
   `acuity run --models gemini-flash --trials 16 --reversals 6 --out results/pilot`. Read
   results/pilot/thresholds.json. For each knob whose status is "never_failed" (the model aces even the
   hardest level), extend that knob's range with harder levels that still pass legibility(). Examples: more
   gauge divisions on a larger radius, sparser labels, more items, smaller items down to the floor. For each
   knob that is "never_passed", add easier levels. The goal is that every knob's breaking point lands INSIDE
   its range. Rerun the pilot after each change; the cache makes unchanged tasks free.
4. Keep `make test` and `make mutate` green. Commit with a message that summarises the knob changes and why.
   Then push.

Acceptance: `acuity models --check` lists every id we use; results/pilot/thresholds.json shows gemini-flash
"converged" on at least 5 of 7 knobs; make test and make mutate pass.
```
Before you move on, check that `results/pilot/thresholds.json` is mostly `"converged"`.

### Step 2 ∥: connection tracing (arrow diagrams). **Sonnet 5.5**, Sat 17:45–20:15, worktree `../acuity-arrows`
```
Read CLAUDE.md, then study acuity/capabilities/gauge.py and counting.py closely and copy their structure.

Add acuity/capabilities/arrows.py: "Connection tracing: directed graph diagrams" (real world: flowcharts,
pipeline and network diagrams, org charts). Scene: N labelled boxes (short labels like "Auth", "Queue",
"DB-2") on a jittered grid, with directed edges drawn as SVG paths that have arrowheads (<marker>).
Question: "Which box does the arrow leaving <A> point to? Options: <comma-separated labels>". The answer is a
box label (answer_type "choice"). Add a choice path to acuity/scorer.py that matches labels
case-insensitively, inside JSON or as a lone label in prose, with tests in tests/test_scorer.py.

Knobs (level 0 easiest), 5–7 levels each:
- n_nodes: 4 -> 16
- crossings: target number of edge crossings, 0 -> 8 (choose edges to hit it; compute crossings geometrically)
- curvature: straight -> strongly curved cubic paths that pass close to other boxes
- arrowhead_px: 12 -> 5 (legibility floor 5 px)

Independent solver rederive(dom, question): read each edge's path `d` from the DOM attrs (handle M/L/C
commands). The END point is where the marker-end sits. Find the box whose bbox touches each endpoint. Parse
<A> from the question and return the target box's label text. Do NOT read spec.data. Mark elements
data-ac="box", "box-label" and "edge".
Legibility: label font >= 10 px, arrowhead >= 5 px, boxes don't overlap, every edge endpoint is within 3 px
of a box border, contrast >= 3.
Ambiguity: exactly one edge leaves <A>, and its end point is > 12 px from every box other than the target.

Register it in acuity/capabilities/__init__.py. Add "arrows" to the parametrized tests in
tests/test_capabilities.py. Add 3 mutants to acuity/mutation.py: arrow direction reversed in render
(rederive), answer names the source box (rederive), arrowhead 2 px (legibility). Make the mutation control
loop cover every registered capability. Then run
`acuity sample --capability arrows --knob crossings --level <max> --png a.png` and LOOK at the image. Adjust
the layout until a person could answer it easily.

Acceptance: make test passes; `acuity mutate` reports every mutant caught; `acuity run --capabilities arrows
--trials 12` runs on mocks; the max-crossings sample is readable by a person. Commit and push the branch.
```

### Step 3 ∥: screen grounding (app screens). **Sonnet 5.5**, Sat 17:45–20:30, worktree `../acuity-screens`
```
Read CLAUDE.md, then study acuity/capabilities/counting.py and gauge.py closely and copy their structure.

Add acuity/capabilities/screens.py: "Screen grounding: admin app screens" (real world: computer-use and
browser agents. An agent that misreads a disabled button or the wrong table row takes the wrong action).
This ties us to Innodata's agentic-AI evaluation work, so it must look like a REAL SaaS admin screen: a
sidebar, a header with a search box, a data table of orders (id, customer, status pill, amount, date), and a
row of action buttons, some disabled (greyed, aria-disabled). Render real HTML, not SVG.

Question family (the rng picks one per task):
 (a) "What is the <column> of order <id>?" (a cell value: "number" with tolerance 0 for amounts, else "choice"
     with the options listed)
 (b) "Which of these buttons is currently disabled? Options: ..." ("choice")
Knobs, 5–7 levels each:
- row_density: 5 -> 40 rows, row height 40 px -> 22 px (floor: 11 px font)
- disabled_subtlety: disabled styling goes from obvious (opacity .35 + grey) to subtle (only the border colour
  differs). Floor: disabled vs enabled still differ by contrast ratio >= 1.25, or by an icon.
- label_similarity: row ids go from distinct to near-duplicates ("#48213" vs "#48231")
- zebra_off: zebra striping and row dividers removed (row tracking gets harder)

Independent solver rederive(dom, question): read cells from DOM text plus bounding boxes and find the row by
geometry (same y band), never by an attribute that encodes the answer. Decide disabled buttons by the DOM
disabled/aria-disabled state AND computed opacity/colour, and fail the gate if the two disagree. Mark elements
data-ac="cell", "row", "button". Legibility: font >= 11 px, row height >= 20 px, text contrast >= 4.5.

Register it; add it to the parametrized tests; add 3 mutants (answer takes the wrong row's value -> rederive;
disabled button rendered enabled -> rederive; 7 px font -> legibility). Run `acuity sample` at the hardest
level of every knob and LOOK at each PNG.

Acceptance: make test passes; acuity mutate catches every mutant; the samples look like a real product
screen. Commit and push the branch.
```

### Step 4: merge + all-capability mock run. **Opus 5.5**, Sat 20:30–21:00, main folder `Acuity`
```
Read CLAUDE.md. Fetch and merge feat/arrows and feat/screens into main. Resolve conflicts in
capabilities/__init__.py, mutation.py, scorer.py and the tests by keeping both sides. Make the CLI default
--capabilities include every registered capability. Run make test, make mutate and make demo. Fix anything
broken WITHOUT weakening any gate. Check that the report shows all 4 capabilities and every mutant caught.
Update README.md (capabilities table, mutant count) and CLAUDE.md (layout). Commit and push.
Acceptance: all green; results/mock-demo/report/index.html shows 4 capabilities and 13+ knobs.
```

### Step 5: real runs. **Opus 5.5**, start Sat 21:00 (it runs in the background; carry on with Step 6)
```
Read CLAUDE.md. Run the real free-tier models now. Budget: stay well under each model's free daily quota.

1. Start `acuity run --models gemini-flash,gemini-flash-lite,gemma-4 --trials 30 --reversals 8 --out
   results/real` with nohup in the background, logging to results/real.log. Tell me how to watch it
   (tail -f). If it stops with QuotaExhausted or crashes, rerun the same command: the cache skips finished
   calls. If 429s are frequent, lower rpm.
   IMPORTANT: runner.run() deletes the out dir at start. That is fine because results are rebuilt from the
   cache, but double-check that cache/responses.jsonl is never deleted.
2. If Ollama is running, run qwen-vl-local into results/local the same way. If OPENROUTER_API_KEY is set, run
   nemotron-or on the gauge capability only with --trials 16 into results/openrouter (50 requests/day).
3. While it runs: add "cost per validated task" to run.json and the report (candidates rendered, gate
   rejections, API calls, wall time per accepted task, $0 spent). Add `acuity combine` to merge several
   results dirs into one report whose prescriptions table has one column per model.
4. When the runs finish: commit results/real (and local/openrouter if present) and cache/responses.jsonl.
   Then run `ACUITY_REPLAY=1 acuity reproduce --out results/real` and confirm it prints REPRODUCED with 0 API
   calls.

Acceptance: results/real/thresholds.json has all 3 Google models on every knob; reproduce passes offline;
the report names the real models (no MOCK banner).
```
If the run is still going at bedtime, leave it running. If it stopped, rerun the same command on Sunday
morning.

### Step 6 ∥: human audit. **Opus 5.5**, Sat 21:00–22:30, second terminal in `Acuity`
```
Read CLAUDE.md. Build the 40-task blind human audit. It proves our hardest tasks are hard for models but not
unreadable for people.

1. Add `acuity audit --n 40 --out validation/`: sample 40 accepted tasks from the HARDEST two levels of every
   knob, stratified across capabilities, and write validation/audit.html. Show one task per screen: the image,
   the question and an input box, with NO answer shown. Make it keyboard-driven (Enter = next), save
   responses to localStorage, and offer a CSV download (task_id,response,seconds). It must work offline from
   file:// with no external JS.
2. Use the impeccable skill on audit.html: run /impeccable audit on it and fix what it finds
   (accessibility, focus states, contrast, mobile). Keep it simple and calm. It's a test page, not a show
   page.
3. Add `acuity audit-score validation/human_audit.csv`: score with the same scorer and write
   validation/human_audit_report.json and .md with human accuracy overall and per capability (Wilson 95% CI),
   next to each model's accuracy on the same tasks (from cached trials; run the missing ones). Add a section
   to the report page.
4. Text-only baseline: run the blind model on every accepted task's question and report its accuracy against
   chance in the report. This is gate 4's evidence at the batch level.

Acceptance: audit.html works offline. After I save the CSV, the report shows "Humans X% vs best model Y% on
the hardest tasks". Commit and push.
```
**You (about 20 min):** open `validation/audit.html`, answer all 40, download the CSV and save it as
`validation/human_audit.csv`. Then run `acuity audit-score validation/human_audit.csv`, then commit and push.

### 23:00 Saturday: feature freeze. No new capabilities or features after this point.

### Step 7: report polish with Impeccable. **Sonnet 5.5**, Sun 07:30–09:30
Before you start: check that the Step 5 run finished (`tail results/real.log`). If it didn't, rerun it,
because the cache resumes it.
Terminal: `claude --model claude-sonnet-5-5`, then type these one at a time:
```
/impeccable document the report generated by acuity/report.py (results/real/report/index.html): write DESIGN.md
```
Then paste:
```
Read CLAUDE.md and DESIGN.md. The report page is generated by acuity/report.py: edit THAT file, never the
generated HTML. After each change, regenerate with `acuity report --out results/real` (or `acuity combine`
if Step 5 added it), screenshot it with Playwright at 1280px and 390px wide, and LOOK at the screenshots.

Goal: a one-page product that a judge understands in 30 seconds.
1. Hero: the line "Other benchmarks tell you a model scored 97%. Acuity tells you the exact point where it
   stops seeing." plus ONE headline chart: every model's threshold per knob, normalised to 0–100% of the
   knob's range (a dot plot: one row per knob, one colour per model, CI whiskers).
2. Plain-English prescriptions per model, generated from thresholds.json ("Gemini Flash reads a dial down to
   N divisions; loses count once items overlap by X%"). Use only real numbers.
3. Keep validation prominent: the 6-gate table, the mutation table and the human audit result.
4. Failure gallery: the model's answer vs the truth; click to enlarge (no JS libraries).
5. Mobile-friendly, works offline, no external JS. Keep the Okabe-Ito colour-blind-safe palette.
Then run, in order: /impeccable critique the report page -> fix the top issues; /impeccable typeset;
/impeccable layout; /impeccable audit (accessibility, responsive) -> fix everything; /impeccable polish.
Finally add .github/workflows/pages.yml that publishes results/real/report plus the images it references to
GitHub Pages, and put the live link at the top of README.md. Keep make test green. Commit and push.
```
**For GitHub Pages:** the repo must be public. Go to GitHub, then Settings → General → Danger zone → Change
visibility. Next, go to Settings → Pages → Source: **GitHub Actions**. Wait until the workflow turns green,
then open the link.

### Step 8: hostile judge. **Opus 5.5**, Sun 09:30–10:30
```
Act as the harshest judge of the Innodata "Visual Task Factory" challenge. Criteria: Working Implementation
25%, Accuracy & Validation 25%, Meaningful Variation 20%, Originality & Engineering 15%, Practical Impact &
Clarity 15%.
1. Clone the repo fresh into /tmp/judge and follow README.md exactly, as a stranger would. List every step
   that fails or is unclear, and fix it.
2. List every claim in README.md and the report. Check each one has a proof link and that the linked file
   actually shows it. Fix claims that aren't backed up, or remove them.
3. Score us 1–10 on each criterion with specific reasons. Then make the 5 highest-value fixes you can finish
   in under 45 minutes without new features (bugs, docs, clearer evidence, a missing test).
4. Run make test, make mutate and make reproduce one final time and paste their outputs into docs/VERIFY.md.
Commit and push.
Acceptance: a fresh clone works end to end; every README claim has a working proof link; docs/VERIFY.md
exists.
```

### Step 9: deck + video script. **Sonnet 5.5**, Sun 10:30–11:00
```
Read README.md, results/real/thresholds.json, the report, validation/human_audit_report.md and
results/mutation/mutation_report.md. Write docs/DECK.md: slide-by-slide content for the organisers' deck
template (team, problem, idea, differentiation vs fixed-tier benchmarks, features, process flow,
architecture, tech stack, validation evidence, results with the real numbers, cost, impact for Innodata
(the frontier set = evaluation and RLVR training data; screen grounding = agentic evaluation), what's next).
Then write docs/VIDEO_SCRIPT.md for a 3-minute video: 0:00–0:20 problem ("models ace benchmarks, so
benchmarks stop telling labs anything"); 0:20–1:20 a live staircase converging on Gemini (terminal log plus
the trace chart); 1:20–2:00 validity proof (gates, all mutants caught, human audit); 2:00–2:40
prescriptions + frontier set; 2:40–3:00 impact. Use only numbers that exist in the repo, and cite the file
next to each one. Commit and push.
```

### You: Sun 11:00–13:00
- **Record the video (≤3 min).** Use the screen recorder (macOS: Cmd+Shift+5; Windows: Win+G) and follow
  VIDEO_SCRIPT.md. For the live staircase shot, run
  `acuity run --models gemini-flash --capabilities gauge --trials 12 --out results/live`. Cached calls replay
  instantly, so use a new `--seed` if you want it to call live.
- **Deck:** copy DECK.md into the organisers' template. Add the report's hero chart and 2 failure images.
- **Submit:** repo link, video link (YouTube unlisted or Drive, viewable by anyone), deck, and the live report
  link. Screenshot the confirmation page.

---

## If you're behind (cut order)
1. Drop Step 3 (screens) before Step 2 (arrows).
2. Drop the Pages workflow (the report can be opened from the repo).
3. Drop the OpenRouter spot check.

**Never cut:** the gates, the mutation test, the human audit, the real runs with cache, and `make reproduce`.
Together they carry half the score.

## If Gemini aces everything
Paste this into Opus 5.5: "Add a compound-stress sweep: after the single-knob sweeps, move two knobs together
(counting overlap + similarity; gauge divisions + needle_gap) and report the 2-D breaking boundary. If a knob
still never fails at its hardest legible level, report 'no breaking point within the legible range' honestly
in the prescriptions; that is a finding, not a failure."

## Troubleshooting
- `acuity: command not found`: run `source .venv/bin/activate` first.
- `Executable doesn't exist` from Playwright: run `python -m playwright install chromium`.
- `model ... is not available`: `.env` is missing the key, or you aren't in the repo folder.
- 429 or quota errors: just rerun the same command later. Finished calls come from the cache.
- `/impeccable` not found in Claude Code: rerun `npx impeccable skills install` in the repo root and restart
  Claude Code.
