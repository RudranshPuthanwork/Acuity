"""Known spec -> known answer; solver agrees with the spec; hand-broken specs fail their gate."""
import random

import pytest

from acuity import capabilities, models
from acuity.factory import Factory, derive_seed
from acuity.render import THEMES


def test_gauge_known_answer():
    cap = capabilities.get("gauge")
    spec = cap.make_spec(random.Random(0), cap.full_levels(), 0, "light")
    spec.data.update(vmax=100, divisions=50, tick_index=21)
    assert cap.answer(spec) == pytest.approx(42.0)


def test_counting_known_answer():
    cap = capabilities.get("counting")
    spec = cap.make_spec(random.Random(0), cap.full_levels(), 0, "light")
    n_targets = sum(1 for it in spec.data["items"] if it["kind"] == "target")
    assert spec.answer == n_targets == cap.knobs()["count"].value(cap.full_levels()["count"])


@pytest.mark.parametrize("cname", ["gauge", "counting"])
@pytest.mark.parametrize("theme", sorted(THEMES))
def test_solver_agrees_in_every_theme(renderer, cname, theme):
    cap = capabilities.get(cname)
    for i in range(2):
        spec = cap.make_spec(random.Random(i), cap.full_levels(), i, theme)
        r = renderer.render(cap.render_body(spec), theme, cap.width, cap.height)
        got = cap.rederive(r.dom, spec.question)
        assert got is not None
        assert abs(float(got) - float(spec.answer)) <= max(spec.tolerance, 1e-6), (theme, spec.answer, got)


@pytest.mark.parametrize("cname", ["gauge", "counting"])
def test_every_knob_level_can_produce_a_valid_task(renderer, tmp_path, cname):
    cap = capabilities.get(cname)
    fac = Factory(renderer, tmp_path, models.get("mock-small"))
    for knob, kd in cap.knobs().items():
        for lvl in (0, kd.n_levels - 1):
            t = fac.build_accepted(cap, cap.full_levels(knob, lvl), ("test", cname, knob, lvl))
            assert t is not None, f"{cname}/{knob} level {lvl} never passes the gates"


def test_same_seed_same_bytes(renderer, tmp_path):
    cap = capabilities.get("gauge")
    a = Factory(renderer, tmp_path / "a", models.get("mock-small")).build(cap, cap.full_levels(), derive_seed(1))
    b = Factory(renderer, tmp_path / "b", models.get("mock-small")).build(cap, cap.full_levels(), derive_seed(1))
    assert a.image_sha256 == b.image_sha256 and a.task_id == b.task_id


def test_hand_broken_spec_fails_rederive(renderer, tmp_path):
    cap = capabilities.get("counting")
    fac = Factory(renderer, tmp_path, models.get("mock-small"))
    spec = cap.make_spec(random.Random(3), cap.full_levels(), 3, "light")
    spec.answer += 1
    t = fac.build(cap, cap.full_levels(), 3, spec=spec)
    assert not t.accepted
    assert [g.gate for g in t.gates if not g.passed] == ["rederive"]
