"""Your own model: python:, http: and hf: adapters go through the same cache, replay and scorer as any provider."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from acuity import models
from acuity.models.base import CacheMiss, ResponseCache

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8"
                    "ffff3f0005fe02fea7d6a6d40000000049454e44ae426082")


def test_python_adapter_example_answers_and_is_cached(tmp_path, monkeypatch):
    cache = ResponseCache(tmp_path / "c.jsonl")
    m = models.get("python:examples/my_model.py", cache)
    assert m.provider == "python" and m.available()
    q = "Which box? Options: Audit, Auth."
    assert m.ask(PNG, q) == "Audit" and m.calls_sent == 1
    assert m.ask(PNG, q) == "Audit" and m.cache_hits == 1
    monkeypatch.setenv("ACUITY_REPLAY", "1")
    assert models.get("python:examples/my_model.py", cache).ask(PNG, q) == "Audit"
    with pytest.raises(CacheMiss):
        models.get("python:examples/my_model.py", cache).ask(PNG, "a question never asked")


def test_python_adapter_cache_follows_the_file(tmp_path):
    f = tmp_path / "m.py"
    f.write_text("def predict(image, question):\n    return {'answer': image.size[0]}\n")
    cache = ResponseCache(tmp_path / "c.jsonl")
    assert json.loads(models.get(f"python:{f}", cache).ask(PNG, "w?"))["answer"] == 1
    f.write_text("def predict(image, question):\n    return '7'\n")
    assert models.get(f"python:{f}", cache).ask(PNG, "w?") == "7"  # edited file: asked again, not replayed


def test_broken_model_fails_at_once_with_its_own_message(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def predict(image, question):\n    raise ValueError('weights not found')\n")
    with pytest.raises(RuntimeError, match="weights not found"):
        models.get(f"python:{f}").ask(PNG, "q")


def test_http_endpoint_format():
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            out = json.dumps({"answer": 42}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        m = models.get(f"http:http://127.0.0.1:{srv.server_address[1]}/predict")
        assert json.loads(m.ask(PNG, "How many?")) == {"answer": 42}
        assert seen["question"] == "How many?" and seen["image"] and "answer" in seen["prompt"]
    finally:
        srv.shutdown()


def test_hf_adapter_uses_the_image_text_pipeline(monkeypatch):
    calls = {}

    def fake_pipe(text, **kw):
        calls["content"] = text[0]["content"]
        return [{"generated_text": '{"answer": 3}'}]

    from acuity.models.custom import HFLocal
    monkeypatch.setattr(HFLocal, "_pipes", {"./my-vlm": fake_pipe})
    assert models.get("hf:./my-vlm").ask(PNG, "Count them.") == '{"answer": 3}'
    assert [c["type"] for c in calls["content"]] == ["image", "text"]
