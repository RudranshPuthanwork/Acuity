"""`acuity rescore` refits saved staircases. The refit must agree exactly with what the live staircase reported."""
import random

from acuity.rescore import refit
from acuity.schema import Trial
from acuity.staircase import run_staircase


def test_refit_matches_live_staircase():
    for seed in range(10):
        rng = random.Random(seed)
        thr = 2.0 + seed % 5

        def trial(level, visit, rng=rng, thr=thr):
            p = 1 / (1 + 2.718 ** ((level - thr) / 0.7))
            return Trial("m", "c", "k", level, f"{level}-{visit}", "", None, rng.random() < p)

        res = run_staircase("m", "c", "k", 8, trial, max_trials=30, reversals=8, seed=seed)
        f = refit([t.level for t in res.trials], [t.correct for t in res.trials], 8, 8, seed)
        assert f["status"] == res.status
        assert f["reversals"] == res.reversals
        assert f["threshold_level"] == res.threshold
        assert (f["ci_level"] is None and res.ci is None) or tuple(f["ci_level"]) == tuple(res.ci)


def test_refit_edge_cases():
    assert refit([0, 2, 4], [True, True, True], 6, 8, 0)["status"] == "never_failed"
    assert refit([0, 0, 0], [False, False, False], 6, 8, 0)["status"] == "never_passed"
    assert refit([], [], 6, 8, 0)["status"] == "no_valid_tasks"
