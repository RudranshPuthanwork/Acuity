"""The local app's HTTP API: read-only views of committed runs, input checks, and the same-origin guard."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from acuity.ui import server


@pytest.fixture(scope="module")
def base():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def _get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.status, r.read()


def _post(url, body, origin=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"Origin": origin} if origin else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_page_and_meta(base):
    code, html = _get(base + "/")
    assert code == 200 and b"Acuity" in html
    meta = json.loads(_get(base + "/api/meta")[1])
    assert {c["name"] for c in meta["capabilities"]} >= {"gauge", "counting", "arrows"}
    assert all(k["label"] for c in meta["capabilities"] for k in c["knobs"])
    assert any(m["mock"] and m["ready"] for m in meta["models"])


def test_committed_runs_are_listed_and_labelled(base):
    runs = {r["name"]: r for r in json.loads(_get(base + "/api/runs")[1])}
    assert runs["mock-demo"]["mock"] is True
    assert runs["real"]["mock"] is False
    detail = json.loads(_get(base + "/api/runs/real")[1])
    assert detail["thresholds"] and detail["findings"]
    tasks = json.loads(_get(base + "/api/runs/real/tasks?show=wrong")[1])
    assert tasks["tasks"] and all(any(not a["correct"] for a in t["answers"]) for t in tasks["tasks"])
    assert all(len(t["gates"]) == 6 for t in tasks["tasks"])


def test_files_cannot_escape_results(base):
    for p in ("/files/results/../.env", "/files/results/..%2f.env", "/static/../server.py"):
        with pytest.raises(urllib.error.HTTPError) as e:
            _get(base + p)
        assert e.value.code == 404


def test_job_input_is_checked(base):
    assert _post(base + "/api/jobs", {"kind": "run", "name": "real", "models": ["mock-small"],
                                      "capabilities": ["gauge"]})[0] == 400
    assert _post(base + "/api/jobs", {"kind": "run", "name": "Bad Name!", "models": ["mock-small"],
                                      "capabilities": ["gauge"]})[0] == 400
    assert _post(base + "/api/jobs", {"kind": "rescore", "run": "../cache"})[0] == 404
    assert _post(base + "/api/jobs", {"kind": "nope"})[0] == 400


def test_cross_origin_posts_are_refused(base):
    code, _ = _post(base + "/api/keys", {"GEMINI_API_KEY": "x"}, origin="https://evil.example")
    assert code == 403


class _Resp:
    def __init__(self, code, data):
        self.status_code, self._d = code, data

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(response=self)


def test_connect_lists_models_and_saves_only_a_working_key(monkeypatch, tmp_path):
    import requests
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    good = {"models": [{"name": "models/gemini-3.8-flash", "displayName": "Gemini Flash",
                        "supportedGenerationMethods": ["generateContent"]},
                       {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]}]}
    monkeypatch.setattr(requests, "get", lambda url, **kw: _Resp(400, {}) if kw["headers"]["x-goog-api-key"] == "bad"
                        else _Resp(200, good))
    code, r = server.connect_provider({"provider": "google", "key": "bad"})
    assert code == 200 and not r["ok"] and not (tmp_path / ".env").exists()
    code, r = server.connect_provider({"provider": "google", "key": "good-key-1234"})
    assert r["ok"] and [m["id"] for m in r["models"]] == ["gemini-3.8-flash"]
    assert "GEMINI_API_KEY=good-key-1234" in (tmp_path / ".env").read_text()
    view = next(p for p in r["providers"] if p["name"] == "google")
    assert view["key"].endswith("1234") and "good-key" not in view["key"]
    server.forget_provider({"provider": "google"})
    assert "GEMINI_API_KEY" not in (tmp_path / ".env").read_text()


def test_local_models_need_no_key_and_explain_when_nothing_runs(monkeypatch, tmp_path):
    import requests

    from acuity import models
    monkeypatch.setattr(server, "ROOT", tmp_path)
    tags = {"models": [{"name": "qwen2.5vl:7b", "details": {"families": ["qwen25vl"]}},
                       {"name": "llava:13b", "details": {"families": ["llama", "clip"]}},
                       {"name": "llama3.1:8b", "details": {"families": ["llama"]}}]}
    monkeypatch.setattr(requests, "get", lambda url, **kw: _Resp(200, tags))
    _, r = server.connect_provider({"provider": "ollama"})
    assert r["ok"] and {m["id"] for m in r["models"] if m["vision"]} == {"qwen2.5vl:7b", "llava:13b"}
    monkeypatch.setattr(requests, "get", lambda url, **kw: _Resp(200, {"data": [{"id": "qwen2.5-vl-7b-instruct"}]}))
    _, r = server.connect_provider({"provider": "local", "url": "http://localhost:1234/v1"})
    assert r["ok"] and r["models"][0]["id"] == "qwen2.5-vl-7b-instruct"
    assert models.get("local:qwen2.5-vl-7b-instruct").provider == "local"

    def down(url, **kw):
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(requests, "get", down)
    _, r = server.connect_provider({"provider": "ollama"})
    assert not r["ok"] and "ollama pull qwen2.5vl:7b" in r["error"]
    _, r = server.connect_provider({"provider": "local"})
    assert not r["ok"] and "LM Studio" in r["error"]


def test_public_mode_refuses_code_keys_and_addresses(base, monkeypatch):
    monkeypatch.setattr(server, "PUBLIC", True)
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-1234")
    started = []
    monkeypatch.setattr(server, "Job", lambda *a: started.append(a))
    monkeypatch.setattr(server, "try_model", lambda b: pytest.fail("ran a visitor's model"))
    monkeypatch.setattr(server, "_save_key", lambda *a: pytest.fail("wrote a visitor's key"))
    for path, body in [("/api/try", {"model": "python:examples/my_model.py"}),
                       ("/api/keys", {"GEMINI_API_KEY": "x"}),
                       ("/api/providers/forget", {"provider": "google"}),
                       ("/api/providers/connect", {"provider": "local", "url": "http://169.254.169.254"})]:
        assert _post(base + path, body)[0] == 403
    for m in ("python:examples/my_model.py", "http:http://169.254.169.254", "hf:x/y", "gemini-flash-lite", "nope"):
        assert _post(base + "/api/jobs", {"kind": "run", "name": "x", "models": ["mock-small", m],
                                          "capabilities": ["gauge"]})[0] == 403
    assert _post(base + "/api/jobs", {"kind": "rescore", "run": "visitor-run"})[0] == 403
    assert started == []
    meta = _get(base + "/api/meta")[1]
    assert b"1234" not in meta + _get(base + "/api/providers")[1]
    assert json.loads(meta)["keys"] == {} and {m["mock"] for m in json.loads(meta)["models"]} == {True}


def test_public_mode_runs_mock_models_under_a_fixed_name(monkeypatch):
    monkeypatch.setattr(server, "PUBLIC", True)
    monkeypatch.setattr(server, "JOBS", {})

    class FakeJob:
        def __init__(self, kind, args, out, label):
            self.id, self.args, self.out, self.status, self.started = "j", args, out, "running", 0.0

        def view(self):
            return {"args": self.args, "out": self.out}
    monkeypatch.setattr(server, "Job", FakeJob)
    code, r = server.start_job({"kind": "run", "name": "rude-name", "models": ["mock-small"],
                                "capabilities": ["gauge"], "trials": 60})
    assert code == 200 and r["out"] == server.PUBLIC_RUN and "rude-name" not in " ".join(r["args"])
    assert r["args"][r["args"].index("--trials") + 1] == str(server.PUBLIC_MAX_TRIALS)
