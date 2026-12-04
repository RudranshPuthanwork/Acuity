"""Every injected generator bug must be caught by the gate designed for it."""
from acuity.mutation import run_mutation


def test_all_mutants_caught(tmp_path):
    rep = run_mutation(tmp_path, n=4, log=lambda *a: None)
    missed = [r["mutant"] for r in rep["mutants"] if not r["caught"]]
    assert not missed, missed
    assert min(rep["controls_accept_rate"].values()) >= 0.75
