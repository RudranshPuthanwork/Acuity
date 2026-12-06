"""Cache and replay: a cached call is never sent twice; replay mode needs no key."""
import pytest

from acuity.models.base import CacheMiss, ResponseCache, VisionModel


class Counting(VisionModel):
    provider = "fake"

    def _call(self, image_png, prompt, meta):
        return '{"answer": 7}'


def test_cache_prevents_second_call(tmp_path):
    c = ResponseCache(tmp_path / "r.jsonl")
    m = Counting("fake", "fake-1", rpm=0, cache=c)
    assert m.ask(b"png", "q") == m.ask(b"png", "q")
    assert m.calls_sent == 1 and m.cache_hits == 1
    # reload from disk
    m2 = Counting("fake", "fake-1", rpm=0, cache=ResponseCache(tmp_path / "r.jsonl"))
    m2.ask(b"png", "q")
    assert m2.calls_sent == 0


def test_replay_mode_never_calls(tmp_path, monkeypatch):
    monkeypatch.setenv("ACUITY_REPLAY", "1")
    m = Counting("fake", "fake-1", rpm=0, cache=ResponseCache(tmp_path / "r.jsonl"))
    with pytest.raises(CacheMiss):
        m.ask(b"other", "q")


def test_env_inline_comment_is_not_a_key(tmp_path, monkeypatch):
    from acuity.cli import _load_env

    (tmp_path / ".env").write_text("GEMINI_API_KEY=            # https://aistudio.google.com/apikey\nX_ID=abc # note\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("X_ID", raising=False)
    _load_env()
    import os
    assert os.environ["GEMINI_API_KEY"] == "" and os.environ["X_ID"] == "abc"


def test_timeout_is_retried(monkeypatch):
    import requests

    calls = []

    class Flaky(VisionModel):
        provider = "fake"

        def _call(self, image_png, prompt, meta):
            calls.append(1)
            if len(calls) == 1:
                raise requests.exceptions.ReadTimeout("slow")
            return '{"answer": 1}'

    monkeypatch.setattr("acuity.models.base.time.sleep", lambda s: None)
    assert Flaky("f", "f", rpm=0).ask(None, "q") == '{"answer": 1}' and len(calls) == 2


def test_failing_model_is_skipped_not_fatal(tmp_path, monkeypatch):
    import json

    from acuity import models
    from acuity.models.base import ProviderUnavailable
    from acuity.models.mock import MockModel
    from acuity.runner import run

    class Flaky(MockModel):
        def _call(self, image_png, prompt, meta):
            if image_png is not None:
                raise ProviderUnavailable("flaky: overloaded")
            return super()._call(image_png, prompt, meta)

    monkeypatch.setitem(models.MODELS, "flaky", (Flaky, "flaky", "", 0))
    monkeypatch.chdir(tmp_path)
    info = run(["mock-small", "flaky"], ["gauge"], 3, tmp_path / "out", max_trials=6, reversals=2,
               log=lambda *a: None, knobs=["divisions", "needle_gap"], blind="mock-small")
    th = json.loads((tmp_path / "out" / "thresholds.json").read_text())
    assert {r["model"] for r in th} == {"mock-small"} and len(th) == 2
    assert "flaky" in info["dropped_models"]


def test_replay_runs_real_model_without_key(tmp_path, monkeypatch):
    """Judges have no API key. In replay mode a real model must not be refused as 'not available'; a reply
    missing from the cache marks where the original run stopped, so the model is dropped there, not fatal."""
    from acuity.runner import run

    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ACUITY_REPLAY", "1")
    monkeypatch.chdir(tmp_path)  # empty cache
    info = run(["mock-small", "gemini-flash-lite"], ["gauge"], 3, tmp_path / "out", max_trials=6, reversals=2,
               log=lambda *a: None, knobs=["divisions"], blind="mock-small")
    assert "gemini-flash-lite" in info["dropped_models"]
