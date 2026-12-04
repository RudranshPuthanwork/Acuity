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
