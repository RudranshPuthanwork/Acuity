"""Smoke test: one accepted task per capability, asked of every real Google model; prints raw replies + score.
Usage: python scripts/smoke_models.py [model,model,...]   (replies are cached like any other call)"""
import sys
import tempfile

from acuity import capabilities, models, scorer
from acuity.cli import _load_env
from acuity.factory import Factory
from acuity.render import Renderer

_load_env()
names = (sys.argv[1] if len(sys.argv) > 1 else "gemini-flash,gemini-flash-lite,gemma-4").split(",")
cache = models.ResponseCache("cache/responses.jsonl")
with Renderer() as R:
    fac = Factory(R, tempfile.mkdtemp(), models.get(models.BLIND_MODEL["real"], cache))
    for cname in capabilities.REGISTRY:
        cap = capabilities.get(cname)
        task = fac.build_accepted(cap, cap.full_levels(None, 0), ("smoke", cname))
        assert task, f"{cname}: no accepted task"
        for n in names:
            raw = models.get(n, cache).ask(task._png, task.spec.question)
            parsed, ok = scorer.score(task.spec, raw)
            print(f"{n:18s} {cname:9s} truth={task.spec.answer} parsed={parsed} ok={ok} raw={raw!r}")
