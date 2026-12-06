# Acuity: one-command targets. Everything runs offline with mock models unless keys are set in .env.
PY ?= python3
SEED ?= 2026
REAL_MODELS ?= gemini-flash,gemini-flash-lite,gemma-4
OUT ?= results/mock-demo

.PHONY: install ui docker-ui quick rescore docker-quick test demo mutate report reproduce real local sample docker-build docker-demo lint clean

install:            ## install package + test deps (uses the Chromium Playwright downloads)
	$(PY) -m pip install -e ".[dev]"
	$(PY) -m playwright install chromium || true

ui:                 ## open the local app at http://127.0.0.1:8765 (runs, live progress, reports, explorer)
	acuity ui

quick:              ## 1-minute taste: 2 capabilities on offline mock models -> results/quick/report/index.html
	acuity run --seed $(SEED) --models mock-frontier,mock-small --capabilities gauge,screen_state --trials 14 --out results/quick
	@echo "open results/quick/report/index.html"

test:               ## unit + integration tests (offline)
	$(PY) -m pytest -q

demo:               ## full pipeline on mock models: tasks, gates, staircases, report (no keys, ~10 min)
	acuity run --seed $(SEED) --models mock-frontier,mock-small --out $(OUT)
	@echo "open $(OUT)/report/index.html"

mutate:             ## inject 19 generator bugs and show the gates catch each one
	acuity mutate --out results/mutation

report:
	acuity report --out $(OUT)

rescore:            ## re-check the committed real run on any OS: answer keys, image hashes, cached replies, scores, fits
	acuity rescore --out results/real
	acuity rescore --out results/flash
	acuity rescore --out results/mock-demo

reproduce:          ## re-run from cache with NO key; byte-identical in Docker or on the machine that made the run
	ACUITY_REPLAY=1 acuity reproduce --out $(OUT)

real:               ## real free-tier run (needs GEMINI_API_KEY in .env); resumable, cached
	acuity run --seed $(SEED) --models $(REAL_MODELS) --trials 40 --out results/real

local:              ## local Qwen-VL via Ollama (ollama pull qwen2.5vl:7b)
	acuity run --seed $(SEED) --models qwen-vl-local --trials 40 --out results/local

sample:
	acuity sample --capability gauge --knob divisions --level 6 --png sample.png

docker-build:
	docker build -t acuity .

docker-quick: docker-build  ## what a judge runs: offline demo + rescore inside the pinned image; report lands in ./results/quick
	docker run --rm -v "$(PWD)/results/quick:/app/results/quick" acuity

docker-demo: docker-build   ## identical fonts + Chromium = byte-identical images on any machine
	docker run --rm -v $(PWD)/results:/app/results -v $(PWD)/cache:/app/cache acuity make demo mutate

lint:
	ruff check acuity tests

clean:
	rm -rf results/*_replay .pytest_cache

docker-ui: docker-build     ## the local app inside the pinned image: open http://127.0.0.1:8765
	docker run --rm -p 127.0.0.1:8765:8765 -v "$(PWD)/results:/app/results" -v "$(PWD)/cache:/app/cache" acuity acuity ui --host 0.0.0.0 --no-browser
