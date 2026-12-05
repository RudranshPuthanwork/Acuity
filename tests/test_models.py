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
