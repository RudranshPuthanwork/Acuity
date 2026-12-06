"""Mistake labels and model resolution that make findings readable and let people test their own models."""
import random

from acuity import capabilities, models
from acuity.diagnose import NO_ANSWER, diagnose


def _spec(cap, knob=None, level=0, seed=3):
    c = capabilities.get(cap)
    return c.make_spec(random.Random(seed), c.full_levels(knob, level), seed, "light")


def test_counting_leafless_lookalikes_are_named():
    s = _spec("counting")
    noleaf = sum(1 for i in s.data["items"] if i["kind"] == "noleaf")
    assert diagnose(s, s.answer + noleaf) == "counted the same-colour fruit without a leaf"
    assert diagnose(s, None) == NO_ANSWER


def test_gauge_tick_errors():
    s = _spec("gauge")
    step = (s.data["vmax"] - s.data["vmin"]) / s.data["divisions"]
    assert diagnose(s, s.answer + step) == "read one minor tick off"
    assert diagnose(s, s.answer + step / 2) == "gave a value between ticks"


def test_table_neighbour_row():
    s = _spec("screen_table")
    t = s.data["target"]
    k = t + 1 if t + 1 < len(s.data["rows"]) else t - 1
    assert diagnose(s, s.data["rows"][k]["amount"]).startswith("read the row")


def test_arrows_and_state_labels_are_known():
    a = _spec("arrows")
    assert diagnose(a, a.data["nodes"][a.data["query"]]["label"]) == "named the box the arrow starts from"
    st = _spec("screen_state")
    wrong = next(b["label"] for b in st.data["buttons"] if not b["disabled"])
    assert diagnose(st, wrong).startswith("picked")


def test_any_provider_model_resolves(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    m = models.get("openai:some-vision-model")
    assert m.provider == "openai" and m.model_id == "some-vision-model" and m.available()
    assert not models.is_mock("openai:some-vision-model")
    calls = {}

    class R:
        status_code = 200

        @staticmethod
        def json():
            return {"choices": [{"message": {"content": '{"answer": 3}'}}]}

    def fake_post(url, headers, json, timeout):
        calls.update(url=url, json=json)
        return R()

    monkeypatch.setattr("acuity.models.providers.requests.post", fake_post)
    assert m._call(b"png", "q", None) == '{"answer": 3}'
    assert calls["url"].endswith("/chat/completions")
    assert calls["json"]["messages"][0]["content"][1]["type"] == "image_url"
