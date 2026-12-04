"""The staircase must recover a known breaking point. Mock patients have hidden thresholds."""
import random

from acuity.models.mock import hidden_threshold
from acuity.schema import Trial
from acuity.staircase import fit_logistic, level_to_value, run_staircase


def test_fit_recovers_threshold():
    rng = random.Random(0)
    xs, ys = [], []
    for _ in range(400):
        x = rng.randrange(0, 9)
        xs.append(x)
        ys.append(rng.random() < 1 / (1 + 2.718 ** ((x - 4.2) / 0.7)))
    t, _ = fit_logistic(xs, ys, 9)
    assert abs(t - 4.2) < 0.4


def test_staircase_converges_on_simulated_observer():
    errs = []
    for seed in range(12):
        rng = random.Random(seed)
        thr = 3.0 + seed % 4

        def trial(level, visit):
            p = 1 / (1 + 2.718 ** ((level - thr) / 0.6))
            return Trial("m", "c", "k", level, f"{level}-{visit}", "", None, rng.random() < p)

        res = run_staircase("m", "c", "k", 9, trial, max_trials=40, reversals=10, seed=seed)
        assert res.status in ("converged", "max_trials")
        errs.append(abs(res.threshold - thr))
    assert sum(errs) / len(errs) < 0.8


def test_never_failing_model_reports_no_threshold():
    res = run_staircase("m", "c", "k", 6, lambda lv, v: Trial("m", "c", "k", lv, "x", "", 1, True), max_trials=20)
    assert res.threshold is None and res.status == "never_failed"


def test_level_to_value_interpolates():
    assert level_to_value([10, 20, 40], 1.5) == 30


def test_mock_thresholds_differ_between_profiles():
    assert hidden_threshold("mock-frontier", "gauge", "divisions", 8) > hidden_threshold("mock-small", "gauge",
                                                                                         "divisions", 8)
