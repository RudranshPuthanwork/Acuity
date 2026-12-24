"""Acuity's local web app: `acuity ui` (default http://127.0.0.1:8765).

Standard library only. Long work (runs, rescore) runs as an `acuity` subprocess, one at a time, and streams
machine-readable progress ("@@{json}" lines, see runner.py) that the page polls. Everything the page shows is read
from the same files the CLI writes under results/, so the GUI and the CLI never disagree.

`acuity ui --public` is for hosting the app on the open internet. Plugging in a model means running a Python file or
calling an address the visitor names, and keys are written to .env, so public mode refuses all of that: visitors can
read the runs, use the explorer, rescore a committed run and evaluate the offline mock models.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from acuity import capabilities, models, report
from acuity.diagnose import diagnose
from acuity.schema import TaskSpec

STATIC = Path(__file__).parent / "static"
ROOT = Path.cwd()
RESULTS = ROOT / "results"
PROTECTED = {"real", "flash", "mock-demo", "pilot", "mutation", "logs"}  # committed evidence: never overwritten
KEYS = ["GEMINI_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ACUITY_OPENAI_BASE_URL", "OLLAMA_HOST",
        "ACUITY_LOCAL_BASE_URL"]
PUBLIC = False  # set by serve(public=True)
PUBLIC_RUN = "visitor-run"  # visitors do not choose the name, because every later visitor sees it
PUBLIC_MAX_TRIALS = 20
PUBLIC_JOB_SECONDS = 15 * 60
PUBLIC_POSTS = re.compile(r"/api/(jobs|jobs/\w+/stop|sample)")
MAX_BODY = 1 << 20
RENDER_LOCK = threading.Lock()  # the explorer opens a Chromium per request: one at a time
IN_DOCKER = Path("/.dockerenv").exists()
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
SPEC_FIELDS = {f.name for f in dataclasses.fields(TaskSpec)}


def _load_env() -> None:
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                v = v.split(" #", 1)[0].split("\t#", 1)[0].strip().strip('"')
                if v:
                    os.environ[k.strip()] = v


def _save_key(name: str, value: str) -> None:
    """Write one key into .env (git-ignored), keeping every other line."""
    p = ROOT / ".env"
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == name:
            if value and not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(line)
    if value and not done:
        out.append(f"{name}={value}")
    p.write_text("\n".join(out) + "\n", encoding="utf-8")
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


def _jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def _posix(p: str) -> str:
    return p.replace("\\", "/")


# ------------------------------------------------------------------------------------------------ jobs
class Job:
    def __init__(self, kind: str, args: list[str], out: str | None, label: str) -> None:
        self.id = f"{int(time.time() * 1000):x}"
        self.kind, self.args, self.out, self.label = kind, args, out, label
        self.events: list[dict] = []
        self.log: list[str] = []
        self.status = "running"
        self.code: int | None = None
        self.started = time.time()
        self.ended: float | None = None
        env = {**os.environ, "ACUITY_EVENTS": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        self.proc = subprocess.Popen([sys.executable, "-u", "-m", "acuity.cli", *args], cwd=ROOT, env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace")
        threading.Thread(target=self._pump, daemon=True).start()
        if PUBLIC:
            timer = threading.Timer(PUBLIC_JOB_SECONDS, self.stop)
            timer.daemon = True
            timer.start()

    def _pump(self) -> None:
        assert self.proc.stdout
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            if line.startswith("@@"):
                try:
                    self.events.append(json.loads(line[2:]))
                    continue
                except json.JSONDecodeError:
                    pass
            self.log.append(line)
        self.code = self.proc.wait()
        self.ended = time.time()
        self.status = "done" if self.code == 0 else ("stopped" if self.status == "stopping" else "failed")

    def stop(self) -> None:
        if self.status == "running":
            self.status = "stopping"
            self.proc.terminate()

    def view(self, since: int = 0) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "label": self.label, "out": self.out, "status": self.status,
                "code": self.code, "started": self.started, "ended": self.ended, "events": self.events[since:],
                "n_events": len(self.events), "log": self.log[-60:]}


JOBS: dict[str, Job] = {}
JOB_LOCK = threading.Lock()


def _running() -> Job | None:
    return next((j for j in JOBS.values() if j.status in ("running", "stopping")), None)


def _public_job(body: dict) -> str | None:
    """Limit a visitor's job to offline work on this server. Returns the reason if it is refused."""
    if body.get("kind") == "rescore" and body.get("run") not in PROTECTED:
        return "The public demo can rescore only the committed runs."
    if body.get("kind") == "run":
        mocks = {n for n in models.MODELS if models.is_mock(n)}
        if not set(body.get("models") or []) <= mocks:
            return "The public demo runs mock models only. Install Acuity to test a real model."
        body["name"] = PUBLIC_RUN
        body["trials"] = min(PUBLIC_MAX_TRIALS, int(body.get("trials", PUBLIC_MAX_TRIALS)))
    return None


def start_job(body: dict) -> tuple[int, dict]:
    with JOB_LOCK:
        busy = _running()
        if busy:
            return 409, {"error": f"'{busy.label}' is still running. Wait for it to finish or stop it first; "
                                  "one run at a time keeps the browser renderer within memory."}
        kind = body.get("kind")
        if PUBLIC:
            refused = _public_job(body)
            if refused:
                return 403, {"error": refused}
            for old in sorted(JOBS, key=lambda i: JOBS[i].started)[:-10]:
                del JOBS[old]
        if kind == "quick":
            args = ["run", "--seed", "2026", "--models", "mock-frontier,mock-small", "--capabilities",
                    "gauge,screen_state", "--trials", "14", "--out", "results/quick"]
            job = Job("run", args, "quick", "Offline demo (mock models)")
        elif kind == "rescore":
            name = str(body.get("run", ""))
            if not re.fullmatch(r"[\w-]+", name) or not (RESULTS / name / "run.json").exists():
                return 404, {"error": f"No run called {name!r}."}
            job = Job("rescore", ["rescore", "--out", f"results/{name}"], name, f"Rescore {name}")
        elif kind == "run":
            name = str(body.get("name", "")).strip().lower()
            if not NAME_RE.match(name):
                return 400, {"error": "Name the run with lower-case letters, digits, - or _ (up to 40)."}
            if name in PROTECTED:
                return 400, {"error": f"'{name}' holds committed results. Choose another name."}
            ms = [m for m in body.get("models", []) if m]
            caps = [c for c in body.get("capabilities", []) if c in capabilities.REGISTRY]
            if not ms or not caps:
                return 400, {"error": "Pick at least one model and one capability."}
            for m in ms:
                try:
                    mdl = models.get(m)
                except SystemExit as e:
                    return 400, {"error": str(e)}
                if not mdl.available():
                    return 400, {"error": f"{m} needs {models.key_hint(m)}. Add it under Settings."}
            args = ["run", "--seed", str(int(body.get("seed", 2026))), "--models", ",".join(ms),
                    "--capabilities", ",".join(caps), "--trials", str(max(6, min(60, int(body.get("trials", 20))))),
                    "--out", f"results/{name}"]
            ks = [k for k in body.get("knobs", []) if k]
            if ks:
                args += ["--knobs", ",".join(ks)]
            job = Job("run", args, name, f"Run {name}")
        else:
            return 400, {"error": "Unknown job."}
        JOBS[job.id] = job
        return 200, job.view()


# ------------------------------------------------------------------------------------------------ data
def meta() -> dict:
    _load_env()
    ms = []
    for n in models.MODELS:
        if PUBLIC and not models.is_mock(n):
            continue
        m = models.get(n)
        ms.append({"name": n, "provider": m.provider, "id": m.model_id, "ready": m.available(),
                   "needs": models.key_hint(n), "mock": models.is_mock(n)})
    caps = []
    for n in capabilities.REGISTRY:
        c = capabilities.get(n)
        caps.append({"name": n, "title": c.title, "real_world": c.real_world, "knobs": [
            {"name": k, "description": d.description,
             "label": report.KNOB_LABEL.get((n, k)) or d.description[:1].upper() + d.description[1:], "values": d.values, "unit": d.unit, "base": d.base_level}
            for k, d in c.knobs().items()]})
    return {"models": ms, "capabilities": caps, "providers": list(models.PROVIDERS),
            "keys": {} if PUBLIC else {k: bool(os.environ.get(k)) for k in KEYS}, "protected": sorted(PROTECTED),
            "root": "" if PUBLIC else str(ROOT), "public": PUBLIC}


def list_runs() -> list[dict]:
    out = []
    if not RESULTS.exists():
        return out
    for d in sorted(RESULTS.iterdir()):
        rj = d / "run.json"
        if not d.is_dir() or not rj.exists():
            continue
        try:
            r = json.loads(rj.read_text())
        except json.JSONDecodeError:
            continue
        n_trials = sum(1 for _ in (d / "trials.jsonl").open()) if (d / "trials.jsonl").exists() else 0
        rs = d / "rescore.json"
        out.append({"name": d.name, "models": r.get("models", []), "capabilities": r.get("capabilities", []),
                    "knobs": r.get("knobs"), "mock": bool(r.get("mock")), "tasks": r.get("accepted_tasks", 0),
                    "answers": n_trials, "frontier": r.get("frontier_tasks", 0), "seed": r.get("seed"),
                    "dropped": r.get("dropped_models") or {}, "modified": rj.stat().st_mtime,
                    "report": (d / "report" / "index.html").exists(), "protected": d.name in PROTECTED,
                    "rescore": json.loads(rs.read_text()).get("ok") if rs.exists() else None})
    out.sort(key=lambda r: -r["modified"])
    return out


def run_detail(name: str) -> dict | None:
    d = RESULTS / name
    if not (d / "run.json").exists():
        return None
    th = json.loads((d / "thresholds.json").read_text()) if (d / "thresholds.json").exists() else []
    from acuity.report import classify, edge_phrase
    from acuity.staircase import level_to_value
    trials = _jsonl(d / "trials.jsonl")
    by: dict[tuple, list] = defaultdict(list)
    for t in trials:
        by[(t["model"], t["capability"], t["knob"])].append(t)
    rows = []
    for r in th:
        kd = capabilities.get(r["capability"]).knobs()[r["knob"]]
        ts = by.get((r["model"], r["capability"], r["knob"]), [])
        c = classify(r, kd.n_levels, ts)
        phrase = (edge_phrase(r["capability"], r["knob"], level_to_value(kd.values, r["threshold_level"]))
                  if c["kind"] == "break" else c["text"])
        rows.append({**r, "kind": c["kind"], "norm": c["norm"], "phrase": phrase, "n_levels": kd.n_levels,
                     "description": kd.description, "correct": sum(t["correct"] for t in ts),
                     "trace": [[t["level"], bool(t["correct"])] for t in ts]})
    findings = (d / "report" / "findings.md").read_text(encoding="utf-8") if (d / "report" / "findings.md").exists() \
        else ""
    rs = d / "rescore.json"
    return {"name": name, "run": json.loads((d / "run.json").read_text()), "thresholds": rows,
            "gates": json.loads((d / "gates_report.json").read_text()) if (d / "gates_report.json").exists() else {},
            "findings": findings, "rescore": json.loads(rs.read_text()) if rs.exists() else None,
            "report": f"/files/results/{name}/report/index.html" if (d / "report" / "index.html").exists() else None}


def run_tasks(name: str, q: dict[str, list[str]]) -> dict | None:
    d = RESULTS / name
    if not (d / "tasks.jsonl").exists():
        return None
    tasks = _jsonl(d / "tasks.jsonl")
    trials = _jsonl(d / "trials.jsonl")
    front = {t["task_id"] for t in _jsonl(d / "frontier" / "frontier.jsonl")}
    answers: dict[str, list] = defaultdict(list)
    tmap = {t["task_id"]: t for t in tasks}
    for t in trials:
        tk = tmap.get(t["task_id"])
        label = ""
        if tk and not t["correct"]:
            spec = TaskSpec(**{k: v for k, v in tk["spec"].items() if k in SPEC_FIELDS})
            label = diagnose(spec, t["parsed"])
        answers[t["task_id"]].append({"model": t["model"], "parsed": t["parsed"], "correct": t["correct"],
                                      "raw": (t.get("raw_response") or "")[:400], "mistake": label,
                                      "knob": t["knob"], "level": t["level"]})
    cap, knob, only = q.get("capability", [""])[0], q.get("knob", [""])[0], q.get("show", ["all"])[0]
    out = []
    for t in tasks:
        sp = t["spec"]
        if cap and sp["capability"] != cap:
            continue
        ans = answers.get(t["task_id"], [])
        if knob and not any(a["knob"] == knob for a in ans):
            continue
        if only == "frontier" and t["task_id"] not in front:
            continue
        if only == "wrong" and not any(not a["correct"] for a in ans):
            continue
        sweep = next((a for a in ans), None)
        out.append({"task_id": t["task_id"], "capability": sp["capability"], "question": sp["question"],
                    "answer": sp["answer"], "tolerance": sp["tolerance"], "theme": sp["theme"], "knobs": sp["knobs"],
                    "image": f"/files/results/{name}/{_posix(t['image_path'])}", "frontier": t["task_id"] in front,
                    "gates": [{"gate": g["gate"], "passed": g["passed"], "detail": g.get("detail", "")}
                              for g in t.get("gates", [])],
                    "sweep": {"knob": sweep["knob"], "level": sweep["level"]} if sweep else None, "answers": ans})
    out.sort(key=lambda x: (x["capability"], -(x["sweep"]["level"] if x["sweep"] else 0), x["task_id"]))
    return {"tasks": out[:400], "total": len(out), "frontier_total": len(front)}


def sample(body: dict) -> tuple[int, dict]:
    cap = body.get("capability")
    if cap not in capabilities.REGISTRY:
        return 400, {"error": "Unknown capability."}
    c = capabilities.get(cap)
    knob = body.get("knob") or None
    if knob and knob not in c.knobs():
        return 400, {"error": "Unknown knob."}
    level = int(body.get("level", 0))
    seed = int(body.get("seed", 1))
    theme = body.get("theme", "light")
    with RENDER_LOCK, tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "s.png"
        r = subprocess.run([sys.executable, "-m", "acuity.cli", "sample", "--capability", cap, "--level", str(level),
                            "--seed", str(seed), "--theme", theme, "--png", str(png)] + (["--knob", knob] if knob else []),
                           cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
        if r.returncode != 0 or not png.exists():
            return 500, {"error": (r.stderr or r.stdout)[-400:]}
        info = json.loads(r.stdout[r.stdout.index("{"):])
        info["png"] = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
    return 200, info


# ------------------------------------------------------------------------------------------------ providers
PROVIDER_INFO = {
    "google": {"title": "Google AI Studio", "key": "GEMINI_API_KEY", "url": None,
               "blurb": "Gemini and Gemma. Free key at aistudio.google.com/apikey."},
    "openai": {"title": "OpenAI or any OpenAI-compatible server", "key": "OPENAI_API_KEY", "url": "ACUITY_OPENAI_BASE_URL",
               "default_url": "https://api.openai.com/v1",
               "blurb": "OpenAI, or a server such as vLLM, LM Studio, llama.cpp, Together or Fireworks."},
    "openrouter": {"title": "OpenRouter", "key": "OPENROUTER_API_KEY", "url": None,
                   "blurb": "Hundreds of hosted models behind one key, including free vision models."},
    "ollama": {"title": "Ollama", "key": None, "url": "OLLAMA_HOST", "default_url": "http://localhost:11434",
               "local": True, "blurb": "Runs models on this computer. No key. Install from ollama.com, then for "
                                        "example: ollama pull qwen2.5vl:7b"},
    "local": {"title": "Local OpenAI-compatible server", "key": None, "url": "ACUITY_LOCAL_BASE_URL",
              "default_url": "http://localhost:1234/v1", "local": True,
              "blurb": "LM Studio, vLLM, llama.cpp server or Jan, serving a vision model on this computer. No key."},
}
_VISION_HINTS = ("vl", "vision", "llava", "gpt-4o", "gpt-4.1", "gpt-5", "o3", "o4", "gemma3", "gemma-3", "gemma4",
                 "moondream", "minicpm-v", "pixtral", "qwen2.5-vl", "qwen3-vl", "llama3.2-vision", "claude")


def _looks_vision(name: str) -> bool | None:
    n = name.lower()
    return True if any(h in n for h in _VISION_HINTS) else None


def _mask(v: str | None) -> str | None:
    if not v:
        return None
    return v if v.startswith("http") else "\u2022" * 6 + v[-4:]


def providers_view() -> list[dict]:
    if PUBLIC:
        return []
    _load_env()
    out = []
    for name, info in PROVIDER_INFO.items():
        key = os.environ.get(info["key"]) if info["key"] else None
        url = os.environ.get(info["url"]) if info["url"] else None
        out.append({"name": name, "title": info["title"], "blurb": info["blurb"], "key_env": info["key"],
                    "url_env": info["url"], "default_url": info.get("default_url"), "key": _mask(key), "url": url,
                    "local": info.get("local", False), "in_docker": IN_DOCKER,
                    "configured": bool(key) or bool(url and name in ("openai", "local"))})
    return out


def list_provider_models(provider: str, key: str | None, url: str | None, timeout: float = 15) -> list[dict]:
    """Ask the provider which models this key can use. Raises ValueError with a readable reason."""
    import requests
    try:
        if provider == "google":
            r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000},
                             headers={"x-goog-api-key": key or ""}, timeout=timeout)
            if r.status_code in (400, 401, 403):
                raise ValueError("Google rejected this key. Check it at aistudio.google.com/apikey.")
            r.raise_for_status()
            ms = [m for m in r.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
            return [{"id": m["name"].removeprefix("models/"), "label": m.get("displayName") or m["name"],
                     "vision": True if any(x in m["name"] for x in ("gemini", "gemma")) else None} for m in ms]
        if provider == "openrouter":
            k = requests.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"},
                             timeout=timeout)
            if k.status_code in (401, 403):
                raise ValueError("OpenRouter rejected this key. Check it at openrouter.ai/settings/keys.")
            r = requests.get("https://openrouter.ai/api/v1/models", timeout=timeout)
            r.raise_for_status()
            out = []
            for m in r.json().get("data", []):
                mods = (m.get("architecture") or {}).get("input_modalities") or []
                if "image" not in mods:
                    continue
                free = m["id"].endswith(":free") or str((m.get("pricing") or {}).get("prompt")) in ("0", "0.0")
                out.append({"id": m["id"], "label": m.get("name") or m["id"], "vision": True, "free": free})
            return out
        if provider in ("openai", "local"):
            base = (url or PROVIDER_INFO[provider]["default_url"]).rstrip("/")
            r = requests.get(base + "/models", headers={"Authorization": f"Bearer {key}"} if key else {},
                             timeout=timeout)
            if r.status_code in (401, 403):
                raise ValueError(f"{base} rejected this key.")
            r.raise_for_status()
            return [{"id": m["id"], "label": m["id"], "vision": _looks_vision(m["id"])} for m in r.json().get("data", [])]
        if provider == "ollama":
            base = (url or PROVIDER_INFO["ollama"]["default_url"]).rstrip("/")
            r = requests.get(base + "/api/tags", timeout=timeout)
            r.raise_for_status()
            out = []
            for m in r.json().get("models", []):
                fam = " ".join((m.get("details") or {}).get("families") or [])
                vis = True if ("clip" in fam or "mllama" in fam) else _looks_vision(m["name"])
                out.append({"id": m["name"], "label": m["name"], "vision": vis})
            if not out:
                raise ValueError("Ollama is running but has no models yet. Pull a vision model, for example: "
                                 "ollama pull qwen2.5vl:7b")
            return out
    except requests.ConnectionError as e:
        raise ValueError(_unreachable(provider, url)) from e
    except requests.Timeout as e:
        raise ValueError(f"{provider} did not answer within {timeout:.0f} seconds.") from e
    except requests.HTTPError as e:
        raise ValueError(f"{provider} answered with HTTP {e.response.status_code}.") from e
    raise ValueError("Unknown provider.")


def _unreachable(provider: str, url: str | None) -> str:
    base = url or PROVIDER_INFO.get(provider, {}).get("default_url") or provider
    docker = (" Inside Docker, use http://host.docker.internal instead of localhost."
              if IN_DOCKER and ("localhost" in base or "127.0.0.1" in base) else "")
    if provider == "ollama":
        return (f"Nothing is answering at {base}. Start Ollama (install it from ollama.com), then pull a vision "
                f"model: ollama pull qwen2.5vl:7b.{docker}")
    if provider == "local":
        return (f"Nothing is answering at {base}. Start your server: in LM Studio, load a vision model and turn on "
                f"the server in the Developer tab; for vLLM or llama.cpp, use its address ending in /v1.{docker}")
    return f"Could not reach {base}. Check the address and your connection."


def connect_provider(body: dict) -> tuple[int, dict]:
    """Test a key (or address) by listing the provider's models; save it to .env only if that works."""
    name = body.get("provider")
    if name not in PROVIDER_INFO:
        return 400, {"error": "Unknown provider."}
    _load_env()
    info = PROVIDER_INFO[name]
    key = (body.get("key") or "").strip() or (os.environ.get(info["key"]) if info["key"] else None)
    url = (body.get("url") or "").strip() or (os.environ.get(info["url"]) if info["url"] else None)
    if url and not re.match(r"^https?://", url):
        return 400, {"error": "The address must start with http:// or https://."}
    if info["key"] and not key and not (name == "openai" and url):
        return 400, {"error": "Paste a key first."}
    try:
        found = list_provider_models(name, key, url)
    except ValueError as e:
        return 200, {"ok": False, "error": str(e), "providers": providers_view()}
    if body.get("key"):
        _save_key(info["key"], key or "")
    if body.get("url") and info["url"]:
        _save_key(info["url"], url or "")
    found.sort(key=lambda m: (m.get("vision") is not True, not m.get("free", False), m["id"]))
    return 200, {"ok": True, "provider": name, "models": found, "providers": providers_view()}


def forget_provider(body: dict) -> tuple[int, dict]:
    name = body.get("provider")
    if name not in PROVIDER_INFO:
        return 400, {"error": "Unknown provider."}
    for env in (PROVIDER_INFO[name]["key"], PROVIDER_INFO[name]["url"]):
        if env:
            _save_key(env, "")
    return 200, {"providers": providers_view()}


def try_model(body: dict) -> tuple[int, dict]:
    """Ask one model one sample task in a subprocess (so a broken user model cannot take the app down)."""
    model = str(body.get("model", "")).strip()
    if not model or len(model) > 400 or "\n" in model:
        return 400, {"error": "Name a model, for example python:examples/my_model.py"}
    cap = body.get("capability") or "gauge"
    if cap not in capabilities.REGISTRY:
        return 400, {"error": "Unknown capability."}
    try:
        r = subprocess.run([sys.executable, "-m", "acuity.cli", "try", "--model", model, "--capability", cap,
                            "--seed", str(int(body.get("seed", 1))), "--json"], cwd=ROOT, capture_output=True,
                           text=True, timeout=900, check=False, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return 200, {"ok": False, "error": "The model did not answer within 15 minutes."}
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("@@TRY")), None)
    if not line:
        return 200, {"ok": False, "error": (r.stderr or r.stdout)[-600:] or "No answer."}
    return 200, json.loads(line[5:])


# ------------------------------------------------------------------------------------------------ http
class Handler(BaseHTTPRequestHandler):
    server_version = "Acuity"
    timeout = 60  # drop a connection that stops sending

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet console
        pass

    def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: Any) -> None:
        self._send(code, json.dumps(obj, default=str).encode(), "application/json")

    def _file(self, base: Path, rel: str) -> None:
        p = (base / rel).resolve()
        if not p.is_relative_to(base.resolve()) or not p.is_file():
            self._json(404, {"error": "not found"})
            return
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        self._send(200, p.read_bytes(), ctype, cache=p.suffix == ".png")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= MAX_BODY:
            self.close_connection = True
            return {}
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}
        return body if isinstance(body, dict) else {}

    def _same_origin(self) -> bool:
        """Refuse writes from other sites (a page elsewhere posting to localhost)."""
        origin = self.headers.get("Origin")
        return not origin or urlparse(origin).netloc == self.headers.get("Host")

    def do_GET(self) -> None:
        u = urlparse(self.path)
        path, q = unquote(u.path), parse_qs(u.query)
        if path in ("/", "/index.html"):
            return self._file(STATIC, "index.html")
        if path.startswith("/static/"):
            return self._file(STATIC, path[len("/static/"):])
        if path.startswith("/files/results/"):
            return self._file(RESULTS, path[len("/files/results/"):])
        if path == "/api/meta":
            return self._json(200, meta())
        if path == "/api/runs":
            return self._json(200, list_runs())
        m = re.fullmatch(r"/api/runs/([\w-]+)(/tasks)?", path)
        if m:
            data = run_tasks(m.group(1), q) if m.group(2) else run_detail(m.group(1))
            return self._json(200 if data is not None else 404, data or {"error": "No such run."})
        if path == "/api/providers":
            return self._json(200, providers_view())
        if path == "/api/jobs":
            return self._json(200, [j.view(len(j.events)) for j in sorted(JOBS.values(), key=lambda j: -j.started)])
        m = re.fullmatch(r"/api/jobs/(\w+)", path)
        if m and m.group(1) in JOBS:
            return self._json(200, JOBS[m.group(1)].view(int(q.get("since", ["0"])[0])))
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if not self._same_origin():
            return self._json(403, {"error": "cross-origin request refused"})
        path = urlparse(self.path).path
        if PUBLIC and not PUBLIC_POSTS.fullmatch(path):
            return self._json(403, {"error": "Not available in the public demo. Install Acuity to use this."})
        body = self._body()
        if path == "/api/jobs":
            return self._json(*start_job(body))
        m = re.fullmatch(r"/api/jobs/(\w+)/stop", path)
        if m and m.group(1) in JOBS:
            JOBS[m.group(1)].stop()
            return self._json(200, JOBS[m.group(1)].view(10**9))
        if path == "/api/sample":
            return self._json(*sample(body))
        if path == "/api/try":
            return self._json(*try_model(body))
        if path == "/api/providers/connect":
            return self._json(*connect_provider(body))
        if path == "/api/providers/forget":
            return self._json(*forget_provider(body))
        if path == "/api/keys":
            for k, v in body.items():
                if k in KEYS and isinstance(v, str):
                    _save_key(k, v.strip())
            return self._json(200, meta())
        self._json(404, {"error": "not found"})


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True,
          public: bool = False) -> None:
    global PUBLIC
    PUBLIC = public
    _load_env()
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}"
    print(f"Acuity is running at {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        try:
            import webbrowser
            threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        except Exception:  # noqa: BLE001, S110 (no browser is fine: the URL is printed)
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for j in JOBS.values():
            j.stop()
        httpd.server_close()


if __name__ == "__main__":
    serve()
