"""Static HTML report: prescriptions, psychometric curves, staircase traces, validation evidence, failure
gallery, frontier set and variation matrix. One self-contained file, no JS libraries, opens from disk."""
from __future__ import annotations

import html
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from acuity import capabilities
from acuity.render import THEMES

PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9"]  # Okabe-Ito, colour-blind safe


def _esc(x: Any) -> str:
    return html.escape(str(x))


def _fmt(v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.3g}"
    return str(v)


def _curve_svg(knob_values: list[Any], unit: str, per_model: dict[str, dict], colors: dict[str, str]) -> str:
    W, H, L, R, T, B = 420, 220, 44, 12, 12, 40
    n = len(knob_values)
    sx = lambda lv: L + (W - L - R) * (lv / max(1, n - 1))  # noqa: E731
    sy = lambda p: T + (H - T - B) * (1 - p)  # noqa: E731
    out = [f'<svg viewBox="0 0 {W} {H}" class="chart" role="img">']
    for p in (0, 0.5, 1):
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(p)}" y2="{sy(p)}" class="grid"/>'
                   f'<text x="{L - 6}" y="{sy(p) + 4}" class="tick" text-anchor="end">{int(p * 100)}%</text>')
    for i, v in enumerate(knob_values):
        out.append(f'<text x="{sx(i)}" y="{H - B + 16}" class="tick" text-anchor="middle">{_esc(v)}</text>')
    out.append(f'<text x="{(L + W - R) / 2}" y="{H - 6}" class="axis" text-anchor="middle">'
               f'harder → ({_esc(unit) or "level"})</text>')
    for m, d in per_model.items():
        c = colors[m]
        if d.get("threshold") is not None and d.get("slope"):
            t, s = d["threshold"], d["slope"]
            pts = " ".join(f"{sx(x / 10):.1f},{sy(1 / (1 + math.exp((x / 10 - t) / s))):.1f}"
                           for x in range(0, (n - 1) * 10 + 1))
            out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2"/>')
            out.append(f'<line x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{T}" y2="{H - B}" stroke="{c}" '
                       f'stroke-dasharray="4 3"/>')
        for lv, (k, tot) in sorted(d["bins"].items()):
            r = 2.5 + min(6, math.sqrt(tot) * 1.5)
            out.append(f'<circle cx="{sx(lv):.1f}" cy="{sy(k / tot):.1f}" r="{r:.1f}" fill="{c}" '
                       f'fill-opacity="0.35" stroke="{c}"><title>{_esc(m)} level {lv}: {k}/{tot}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def _trace_svg(trials: list[dict], n_levels: int, color: str) -> str:
    W, H, P = 200, 60, 6
    if not trials:
        return ""
    sx = lambda i: P + (W - 2 * P) * i / max(1, len(trials) - 1)  # noqa: E731
    sy = lambda lv: H - P - (H - 2 * P) * lv / max(1, n_levels - 1)  # noqa: E731
    pts = " ".join(f"{sx(i):.1f},{sy(t['level']):.1f}" for i, t in enumerate(trials))
    dots = "".join(f'<circle cx="{sx(i):.1f}" cy="{sy(t["level"]):.1f}" r="2.6" '
                   f'fill="{color if t["correct"] else "var(--bg)"}" stroke="{color}"/>' for i, t in enumerate(trials))
    return f'<svg viewBox="0 0 {W} {H}" class="trace"><polyline points="{pts}" fill="none" stroke="{color}" ' \
           f'stroke-opacity="0.5"/>{dots}</svg>'


def _knobs(cap: Any, run: dict) -> list:
    sel = run.get("knobs")
    return [(k, d) for k, d in cap.knobs().items() if not sel or k in sel]


def build_report(out: Path, mutation_dir: Path | None = None) -> Path:
    out = Path(out)
    run = json.loads((out / "run.json").read_text())
    th = json.loads((out / "thresholds.json").read_text())
    gates = json.loads((out / "gates_report.json").read_text())
    trials = [json.loads(line) for line in (out / "trials.jsonl").read_text().splitlines() if line]
    tasks = {json.loads(line)["task_id"]: json.loads(line)
             for line in (out / "tasks.jsonl").read_text().splitlines() if line}
    frontier = [json.loads(line) for line in (out / "frontier" / "frontier.jsonl").read_text().splitlines() if line]
    mut = None
    for cand in [mutation_dir, out / "mutation", Path("results/mutation")]:
        if cand and (Path(cand) / "mutation_report.json").exists():
            mut = json.loads((Path(cand) / "mutation_report.json").read_text())
            break
    audit_path = Path("validation/human_audit.csv")

    model_names = run["models"]
    colors = {m: PALETTE[i % len(PALETTE)] for i, m in enumerate(model_names)}
    by_key: dict[tuple, list[dict]] = defaultdict(list)
    for t in trials:
        by_key[(t["model"], t["capability"], t["knob"])].append(t)
    th_key = {(r["model"], r["capability"], r["knob"]): r for r in th}

    s: list[str] = []
    a = s.append
    mock_banner = ('<div class="banner">MOCK RUN: these models are offline simulators with hidden thresholds, used to '
                   'prove the pipeline end to end. Real numbers come from cached Gemini/Gemma/Qwen runs.</div>'
                   if run.get("mock") else "")
    a(f"<header><h1>Acuity <span>an eye exam for vision models</span></h1>"
      f"<p>Seed <code>{run['seed']}</code> · {len(model_names)} models · {len(run['capabilities'])} capabilities · "
      f"{run['accepted_tasks']} validated tasks · {len(trials)} model answers · "
      f"{run['frontier_tasks']} frontier tasks</p>{mock_banner}</header>")

    # ---- prescriptions ----
    a("<section><h2>Vision prescriptions</h2><p class='lede'>The level of each difficulty knob at which a model "
      "drops to 50% correct, found by an adaptive staircase (dashed lines below). Higher = sees more.</p>")
    a("<table><thead><tr><th>Capability / knob</th>" + "".join(
        f"<th><span class='sw' style='background:{colors[m]}'></span>{_esc(m)}</th>" for m in model_names)
      + "</tr></thead><tbody>")
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        for knob, kd in _knobs(cap, run):
            a(f"<tr><td><b>{_esc(cap.title)}</b><br><span class='muted'>{_esc(kd.description)}</span></td>")
            for m in model_names:
                r = th_key.get((m, cname, knob))
                if not r:
                    a("<td>–</td>")
                    continue
                if r["threshold_value"] is not None:
                    ci = r["ci_value"]
                    a(f"<td><b>{_fmt(r['threshold_value'])}</b> {_esc(kd.unit)}<br><span class='muted'>90% CI "
                      f"{_fmt(ci[0])}–{_fmt(ci[1])} · {r['trials']} trials</span></td>")
                else:
                    label = {"never_failed": "no break in legible range", "never_passed": "fails at easiest level"
                             }.get(r["status"], r["status"])
                    a(f"<td><span class='muted'>{_esc(label)} · {r['trials']} trials</span></td>")
            a("</tr>")
    a("</tbody></table></section>")

    # ---- curves ----
    a("<section><h2>Psychometric curves</h2><p class='lede'>One knob changes at a time while the scene type is held "
      "fixed, so a drop in accuracy is caused by that knob. Dots: observed accuracy per level (size = trials). "
      "Lines: fitted logistic. Traces: the staircase, filled = correct.</p><div class='grid2'>")
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        for knob, kd in _knobs(cap, run):
            per_model = {}
            traces = []
            for m in model_names:
                ts = by_key.get((m, cname, knob), [])
                bins: dict[int, list[int]] = defaultdict(lambda: [0, 0])
                for t in ts:
                    bins[t["level"]][0] += t["correct"]
                    bins[t["level"]][1] += 1
                r = th_key.get((m, cname, knob), {})
                per_model[m] = {"bins": {k: tuple(v) for k, v in bins.items()},
                                "threshold": r.get("threshold_level"), "slope": r.get("slope")}
                traces.append(f"<div class='tr'><span class='sw' style='background:{colors[m]}'></span>"
                              f"{_trace_svg(ts, kd.n_levels, colors[m])}</div>")
            a(f"<figure><figcaption><b>{_esc(cname)}</b> · {_esc(kd.description)}</figcaption>"
              f"{_curve_svg(kd.values, kd.unit, per_model, colors)}<div class='traces'>{''.join(traces)}</div>"
              f"</figure>")
    a("</div></section>")

    # ---- validation ----
    a("<section><h2>Validation: why every answer is right</h2><p class='lede'>Answers are computed from the scene "
      "spec in code before any image exists. A task ships only if it passes all 6 gates.</p>")
    gate_desc = {
        "rederive": "an independent solver reads the rendered page (geometry, colour, text) and must agree",
        "legibility": "every element the question depends on meets pixel-size, contrast and visibility floors",
        "unambiguous": "the right answer is separated from the nearest wrong one by more than the tolerance",
        "needs_image": "a text-only model given the question alone must not get it right",
        "look_invariant": "the same scene re-rendered in an opposite-luminance theme gives the same answer",
        "not_duplicate": "perceptual hash far from every accepted task with the same answer",
    }
    a("<table><thead><tr><th>Gate</th><th>What it checks</th>" + "".join(
        f"<th>{_esc(c)} rejections</th>" for c in run["capabilities"]) + "</tr></thead><tbody>")
    for g, desc in gate_desc.items():
        a(f"<tr><td><code>{g}</code></td><td>{desc}</td>" + "".join(
            f"<td>{gates[c]['rejected_by_gate'].get(g, 0)}</td>" for c in run["capabilities"]) + "</tr>")
    a("<tr><td colspan=2><b>Accepted / candidates</b></td>" + "".join(
        f"<td><b>{gates[c]['accepted']}</b> / {gates[c]['candidates']}</td>" for c in run["capabilities"])
      + "</tr></tbody></table>")
    if mut:
        a(f"<h3>Mutation test: {mut['caught']} of {mut['total']} injected bugs caught</h3>"
          "<table><thead><tr><th>Injected bug</th><th>Designed gate</th><th>Rejected</th><th>Gates fired</th>"
          "<th></th></tr></thead><tbody>")
        for r in mut["mutants"]:
            fired = ", ".join(f"{k}×{v}" for k, v in r["gates_fired"].items())
            a(f"<tr><td>{_esc(r['bug'])}<br><span class='muted'>{_esc(r['mutant'])}</span></td>"
              f"<td><code>{r['expected_gate']}</code></td><td>{r['rejected']}/{r['n']}</td><td>{_esc(fired)}</td>"
              f"<td>{'✅' if r['caught'] else '❌'}</td></tr>")
        a("</tbody></table>")
    if audit_path.exists():
        a(f"<p>Human audit: see <code>{audit_path}</code>.</p>")
    else:
        a("<p class='muted'>Human audit: pending (<code>make audit</code>).</p>")
    a("</section>")

    # ---- failure gallery ----
    wrong = [t for t in trials if not t["correct"]]
    wrong.sort(key=lambda t: (-t["level"], t["model"]))
    seen_tasks = set()
    gal = []
    for t in wrong:
        if t["task_id"] in seen_tasks or len(gal) >= 16:
            continue
        seen_tasks.add(t["task_id"])
        task = tasks.get(t["task_id"], {})
        q = task.get("spec", {}).get("question", "")
        gal.append(f"<figure class='fail'><img loading='lazy' src='../{_esc(t['image_path'])}' alt=''>"
                   f"<figcaption><b>{_esc(t['model'])}</b> said <span class='bad'>{_esc(_fmt(t['parsed']))}</span>, "
                   f"truth <span class='good'>{_esc(_fmt(t['truth']))}</span><br><span class='muted'>"
                   f"{_esc(t['capability'])}/{_esc(t['knob'])} level {t['level']} · {_esc(q[:110])}</span>"
                   f"</figcaption></figure>")
    a("<section><h2>Failure gallery</h2><p class='lede'>Hardest-level mistakes, each on a task that passed all six "
      "gates.</p><div class='gallery'>" + "".join(gal) + "</div></section>")

    # ---- frontier + variation ----
    a(f"<section><h2>Frontier set</h2><p>{len(frontier)} validated tasks that every model that saw them got wrong, "
      "exported as <code>frontier/frontier.jsonl</code> + PNGs: evaluation data right at the edge of what models "
      "can do.</p></section>")
    var = defaultdict(int)
    themes_used = defaultdict(set)
    for tk in tasks.values():
        sp = tk["spec"]
        var[sp["capability"]] += 1
        themes_used[sp["capability"]].add(sp["theme"])
    a("<section><h2>Variation matrix</h2><table><thead><tr><th>Capability</th><th>Knobs (levels)</th>"
      "<th>Themes used</th><th>Accepted tasks</th></tr></thead><tbody>")
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        knobs = ", ".join(f"{k} ({d.n_levels})" for k, d in cap.knobs().items())
        a(f"<tr><td>{_esc(cap.title)}<br><span class='muted'>{_esc(cap.real_world)}</span></td><td>{_esc(knobs)}"
          f"</td><td>{len(themes_used[cname])} / {len(THEMES)}</td><td>{var[cname]}</td></tr>")
    a("</tbody></table></section>")
    a(f"<footer>Reproduce: <code>make reproduce</code> rescoring from <code>cache/responses.jsonl</code> with no API "
      f"key. Run config: <code>{_esc(json.dumps({k: run[k] for k in ('seed', 'max_trials', 'reversals', 'blind_model')}))}"
      f"</code></footer>")

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Acuity report</title><style>
:root{{--bg:#fbfbfa;--fg:#1c1d1f;--muted:#6b6f76;--line:#e3e3e0;--card:#fff;--bad:#c0392b;--good:#1e8449}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111214;--fg:#e8e8e6;--muted:#9a9ea6;--line:#2a2c30;--card:#18191c;
--bad:#ff7b6b;--good:#5fd38d}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}}
header,section,footer{{max-width:1120px;margin:0 auto;padding:16px}}
h1{{font-size:30px;margin:12px 0 4px}} h1 span{{font-weight:400;color:var(--muted);font-size:18px}}
h2{{font-size:20px;border-top:1px solid var(--line);padding-top:20px}} .lede{{color:var(--muted);max-width:760px}}
.banner{{background:#fff4ce;color:#5c4400;border-radius:8px;padding:8px 12px;margin-top:8px}}
table{{border-collapse:collapse;width:100%;background:var(--card);font-size:14px}}
th,td{{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}}
.muted{{color:var(--muted);font-size:12.5px}} code{{font-size:12.5px}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}}
.grid2{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px}}
figure{{margin:0;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px}}
.chart{{width:100%;height:auto}} .chart .grid{{stroke:var(--line)}} .chart text{{fill:var(--muted);font-size:11px}}
.traces{{display:flex;flex-wrap:wrap;gap:6px}} .tr{{display:flex;align-items:center}} .trace{{width:150px}}
.gallery{{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px}}
.fail img{{width:100%;border-radius:6px;display:block}} .bad{{color:var(--bad);font-weight:600}}
.good{{color:var(--good);font-weight:600}} footer{{color:var(--muted);font-size:13px;padding-bottom:40px}}
</style></head><body>{''.join(s)}</body></html>"""
    rdir = out / "report"
    rdir.mkdir(exist_ok=True)
    (rdir / "index.html").write_text(page, encoding="utf-8")
    return rdir / "index.html"
