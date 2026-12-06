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
