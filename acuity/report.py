"""Static HTML report: the eye chart, prescriptions with confidence intervals, difficulty ladders, psychometric
curves, staircase traces, validation evidence, failure gallery, frontier set and variation matrix.

One self-contained file next to the run's images. No JS libraries; a few lines of inline JS open images in a
<dialog>, and every image is also a plain link, so the page works with scripts off and from file://.
"""
from __future__ import annotations

import csv
import dataclasses
import html
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from acuity import capabilities
from acuity.diagnose import diagnose
from acuity.render import THEMES
from acuity.schema import TaskSpec
from acuity.staircase import level_to_value

# Okabe-Ito, colour-blind safe. Light and dark variants keep >= 3:1 against the page.
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]
PALETTE_DARK = ["#56B4E9", "#FF8A3D", "#2FD1A0", "#E89CC8", "#F0B429", "#9AD4F5"]

# The classic Snellen letter rows. Each row is drawn smaller, like the real chart.
SNELLEN = ["E", "F P", "T O Z", "L P E D", "P E C F D", "E D F C Z P", "F E L O P Z D", "D E F P O T E C"]

CATEGORICAL = {
    ("screen_table", "row_guides"): ["zebra stripes and dividers", "dividers only", "no row guides"],
    ("screen_state", "style_mix"): ["uniform buttons", "one primary button", "mixed primary and ghost buttons"],
}


INTEGER_KNOBS = {("gauge", "divisions"), ("counting", "count"), ("arrows", "n_nodes"), ("arrows", "crossings"),
                 ("screen_table", "rows"), ("screen_table", "id_similarity"), ("screen_state", "n_buttons"),
                 ("gauge", "needle_gap"), ("counting", "item_size"), ("arrows", "arrowhead_px"),
                 ("counting", "similarity")}


KNOB_LABEL = {
    ("screen_table", "row_guides"): "Row guides taken away",
    ("screen_table", "id_similarity"): "Order ids that look alike",
    ("screen_table", "rows"): "Rows in the table",
    ("screen_state", "style_mix"): "Button styles mixed",
    ("screen_state", "disabled_subtlety"): "Disabled button looks enabled",
    ("gauge", "label_every"): "Labels thinned out",
    ("gauge", "needle_gap"): "Needle stops short of the scale",
    ("counting", "overlap"): "Items overlapping",
    ("counting", "similarity"): "Look-alikes closer in colour",
    ("arrows", "curvature"): "Arrows bent",
}


def _esc(x: Any) -> str:
    return html.escape(str(x))


def _num(v: float) -> str:
    if v is None:
        return "–"
    if abs(v - round(v)) < 0.05 and abs(v) >= 1:
        return str(round(v))
    return f"{v:.2g}" if abs(v) < 1 else f"{v:.3g}"


def _fmt(v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:,.6g}"
    return str(v)


def edge_phrase(cap: str, knob: str, v: float) -> str:
    """The physical meaning of a knob value, in words a non-specialist can read."""
    if (cap, knob) in CATEGORICAL:
        labels = CATEGORICAL[(cap, knob)]
        return labels[max(0, min(len(labels) - 1, round(v)))]
    n = _num(v)
    if (cap, knob) in INTEGER_KNOBS:
        n = str(round(v))
    pct = f"{v * 100:.0f}%"
    return {
        ("gauge", "divisions"): f"{n} minor divisions on the dial",
        ("gauge", "label_every"): f"a label every {n} major ticks",
        ("gauge", "needle_gap"): f"a needle stopping {n} px short of the scale",
        ("counting", "count"): f"{n} items to count",
        ("counting", "overlap"): f"items {pct} overlapped",
        ("counting", "similarity"): f"look-alikes {n}° of hue away",
        ("counting", "item_size"): f"items {n} px across",
        ("arrows", "n_nodes"): f"{n} boxes in the diagram",
        ("arrows", "crossings"): f"{n} arrows crossing the traced one",
        ("arrows", "curvature"): f"arrows bent by {pct} of their length",
        ("arrows", "arrowhead_px"): f"{n} px arrowheads",
        ("screen_table", "rows"): f"{n} table rows",
        ("screen_table", "id_similarity"): f"order ids sharing {n} leading digits",
        ("screen_state", "disabled_subtlety"): f"a disabled button at {n} opacity",
        ("screen_state", "n_buttons"): f"{n} buttons in the toolbar",
    }.get((cap, knob), f"{n}")


def classify(r: dict | None, n_levels: int, trials: list[dict]) -> dict:
    """Turn a threshold row into what the report says: a break point, or one of the edge cases."""
    if not r:
        return {"kind": "missing", "norm": None, "text": "Not run"}
    t, st = r.get("threshold_level"), r.get("status")
    if st == "no_valid_tasks":
        return {"kind": "missing", "norm": None, "text": "No valid tasks"}
    if st == "never_failed" or (t is not None and t > n_levels - 1):
        return {"kind": "nobreak", "norm": 1.0, "text": "No break: passes the hardest level"}
    if st == "never_passed" or (t is not None and t < 0):
        return {"kind": "easiest", "norm": 0.0, "text": "Fails at the easiest level"}
    if t is None:
        # Fit fell outside the range without a clean all-pass or all-fail. Read the direction off the trials.
        low = min((x["level"] for x in trials), default=0)
        at_low = [x["correct"] for x in trials if x["level"] == low]
        if at_low and sum(at_low) / len(at_low) < 0.5:
            return {"kind": "easiest", "norm": 0.0, "text": "Fails at the easiest level"}
        return {"kind": "unclear", "norm": None, "text": "No clear break in the trials run"}
    return {"kind": "break", "norm": t / max(1, n_levels - 1), "text": ""}


# ---------------------------------------------------------------------------------------------------- charts
def _range_svg(kd: Any, rows: list[tuple[str, dict, dict]], colors: dict[str, str]) -> str:
    """One knob's range as a ruler from easiest to hardest, with each model's 50% point and its 90% CI."""
    W, L, R = 360, 10, 10
    lane = 16
    H = 30 + lane * len(rows)
    n = kd.n_levels
    sx = lambda lv: L + (W - L - R) * (max(-0.5, min(n - 0.5, lv)) + 0.5) / n
    out = [(f'<svg viewBox="0 0 {W} {H}" class="ruler" role="img" aria-label="{_esc(kd.description)}: '
            f'50% points per model">')]
    out.append(f'<rect x="{L}" y="4" width="{W - L - R}" height="{H - 26}" class="track" rx="3"/>')
    for i, v in enumerate(kd.values):
        x = sx(i)
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="4" y2="{H - 22}" class="tickline"/>')
        if n <= 6 or i in (0, n - 1) or i % 2 == 0:
            out.append(f'<text x="{x:.1f}" y="{H - 8}" class="tick" text-anchor="middle">{_esc(v)}</text>')
    for j, (m, r, c) in enumerate(rows):
        y = 12 + lane * j
        col = colors[m]
        if c["kind"] == "break":
            lo, hi = (r.get("ci_level") or [None, None])
            if lo is not None:
                out.append(f'<line x1="{sx(lo):.1f}" x2="{sx(hi):.1f}" y1="{y}" y2="{y}" stroke="{col}" '
                           f'stroke-width="3" stroke-linecap="round" opacity="0.45"/>')
            out.append(f'<circle cx="{sx(r["threshold_level"]):.1f}" cy="{y}" r="5.5" fill="{col}" '
                       f'stroke="var(--paper)" stroke-width="1.5"><title>{_esc(m)}: level '
                       f'{r["threshold_level"]}</title></circle>')
        elif c["kind"] == "nobreak":
            x = sx(n - 0.5)
            out.append(f'<path d="M{x - 9:.1f},{y - 5} L{x - 1:.1f},{y} L{x - 9:.1f},{y + 5}" fill="none" '
                       f'stroke="{col}" stroke-width="2.4"><title>{_esc(m)}: no break</title></path>')
        elif c["kind"] == "easiest":
            x = sx(-0.5)
            out.append(f'<path d="M{x + 9:.1f},{y - 5} L{x + 1:.1f},{y} L{x + 9:.1f},{y + 5}" fill="none" '
                       f'stroke="{col}" stroke-width="2.4"><title>{_esc(m)}: fails at easiest</title></path>')
    out.append("</svg>")
    return "".join(out)


def _curve_svg(knob_values: list[Any], unit: str, per_model: dict[str, dict], colors: dict[str, str]) -> str:
    W, H, L, R, T, B = 420, 210, 40, 12, 12, 40
    n = len(knob_values)
    sx = lambda lv: L + (W - L - R) * (lv / max(1, n - 1))
    sy = lambda p: T + (H - T - B) * (1 - p)
    out = [f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="accuracy by level">']
    for p in (0, 0.5, 1):
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(p)}" y2="{sy(p)}" class="{"half" if p == 0.5 else "grid"}"/>'
                   f'<text x="{L - 6}" y="{sy(p) + 4}" class="tick" text-anchor="end">{int(p * 100)}%</text>')
    for i, v in enumerate(knob_values):
        out.append(f'<text x="{sx(i)}" y="{H - B + 16}" class="tick" text-anchor="middle">{_esc(v)}</text>')
    out.append(f'<text x="{(L + W - R) / 2}" y="{H - 6}" class="axis" text-anchor="middle">'
               f'harder to the right{" (" + _esc(unit) + ")" if unit else ""}</text>')
    for m, d in per_model.items():
        c = colors[m]
        if d.get("threshold") is not None and d.get("slope"):
            t, s = d["threshold"], d["slope"]
            pts = " ".join(f"{sx(x / 10):.1f},{sy(1 / (1 + math.exp((x / 10 - t) / s))):.1f}"
                           for x in range((n - 1) * 10 + 1))
            out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2.2"/>')
            out.append(f'<line x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{sy(0.5)}" y2="{H - B}" stroke="{c}" '
                       f'stroke-dasharray="3 3"/>')
        for lv, (k, tot) in sorted(d["bins"].items()):
            r = 2.5 + min(6, math.sqrt(tot) * 1.5)
            out.append(f'<circle cx="{sx(lv):.1f}" cy="{sy(k / tot):.1f}" r="{r:.1f}" fill="{c}" '
                       f'fill-opacity="0.3" stroke="{c}"><title>{_esc(m)} level {lv}: {k}/{tot}</title></circle>')
    out.append("</svg>")
    return "".join(out)


def _trace_svg(trials: list[dict], n_levels: int, color: str, label: str) -> str:
    W, H, P = 220, 56, 6
    if not trials:
        return ""
    sx = lambda i: P + (W - 2 * P) * i / max(1, len(trials) - 1)
    sy = lambda lv: H - P - (H - 2 * P) * lv / max(1, n_levels - 1)
    pts = " ".join(f"{sx(i):.1f},{sy(t['level']):.1f}" for i, t in enumerate(trials))
    dots = "".join(f'<circle cx="{sx(i):.1f}" cy="{sy(t["level"]):.1f}" r="2.8" '
                   f'fill="{color if t["correct"] else "var(--paper)"}" stroke="{color}" stroke-width="1.3"/>'
                   for i, t in enumerate(trials))
    return (f'<svg viewBox="0 0 {W} {H}" class="trace" role="img" aria-label="{_esc(label)} staircase: '
            f'{len(trials)} trials"><polyline points="{pts}" fill="none" stroke="{color}" stroke-opacity="0.45"/>'
            f'{dots}</svg>')


def _eye_chart(model_norms: dict[str, tuple[float, int]], colors: dict[str, str]) -> str:
    """The hero: a Snellen chart. Each model's line is drawn where, on average over every knob, it stops seeing."""
    rows = len(SNELLEN)
    out = [('<div class="chart-card" role="img" aria-label="Eye chart: each coloured line marks where a model '
            'stops seeing, averaged over every knob">')]
    # Where each model's line sits: between row floor(norm*rows) and the next.
    marks: dict[int, list[str]] = defaultdict(list)
    for m, (norm, _) in model_norms.items():
        marks[max(0, min(rows, round(norm * rows)))].append(m)
    for i in range(rows + 1):
        for m in marks.get(i, []):
            out.append(f'<div class="rxline" style="--c:{colors[m]}"><span>{_esc(m)}</span></div>')
        if i < rows:
            size = 84 * (0.75 ** i)
            out.append(f'<div class="row"><span class="ln">{i + 1}</span>'
                       f'<span class="letters" style="font-size:{size:.1f}px">{SNELLEN[i]}</span></div>')
    out.append("</div>")
    return "".join(out)


def _short(cap: Any) -> str:
    t = cap.title.split(":")[-1].strip()
    return t[:1].upper() + t[1:]


def _findings(run: dict, model_names: list[str], knob_rows: list, cls: dict, th_key: dict, trials: list[dict],
              tasks: dict) -> list[dict]:
    fields = {f.name for f in dataclasses.fields(TaskSpec)}
    out = []
    for m in model_names:
        strong, weak = [], []
        for (c, cap, k, kd) in knob_rows:
            cc = cls[(m, c, k)]
            name = f"{_short(cap)}, {(KNOB_LABEL.get((c, k)) or kd.description).lower()}"
            if cc["kind"] == "nobreak":
                strong.append((1.0, name, f"no break, even at {edge_phrase(c, k, kd.values[-1])}"))
            elif cc["kind"] == "easiest":
                weak.append((0.0, name, f"fails even at the easiest level ({edge_phrase(c, k, kd.values[0])})"))
            elif cc["kind"] == "break":
                r = th_key[(m, c, k)]
                phrase = edge_phrase(c, k, level_to_value(kd.values, r["threshold_level"]))
                if cc["norm"] >= 2 / 3:
                    strong.append((cc["norm"], name, f"holds up until {phrase}"))
                elif cc["norm"] <= 1 / 3:
                    weak.append((cc["norm"], name, f"breaks already at {phrase}"))
        strong.sort(key=lambda x: -x[0])
        weak.sort(key=lambda x: x[0])
        pats: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for t in trials:
            if t["model"] != m or t["correct"] or t["task_id"] not in tasks:
                continue
            spec = TaskSpec(**{k: v for k, v in tasks[t["task_id"]]["spec"].items() if k in fields})
            pats[t["capability"]][diagnose(spec, t["parsed"])] += 1
        patterns = []
        for c in run["capabilities"]:
            if pats.get(c):
                lab, k = max(pats[c].items(), key=lambda kv: (kv[1], kv[0]))
                patterns.append((_short(capabilities.get(c)), lab, k, sum(pats[c].values())))
        out.append({"model": m, "strong": [(n, t) for _, n, t in strong], "weak": [(n, t) for _, n, t in weak],
                    "patterns": patterns})
    return out


def _findings_md(run: dict, findings: list[dict], is_mock: bool) -> str:
    lines = [f"# Findings{' (MOCK: simulated models, not real results)' if is_mock else ''}", "",
             f"Run: seed {run['seed']}, up to {run['max_trials']} trials per knob. Generated by `acuity report`.", ""]
    for f in findings:
        lines += [f"## {f['model']}", "", "**Holds up**", ""]
        lines += [f"- {c}: {t}" for c, t in f["strong"]] or ["- nothing in this range"]
        lines += ["", "**Breaks early**", ""]
        lines += [f"- {c}: {t}" for c, t in f["weak"]] or ["- nothing in this range"]
        lines += ["", "**How it fails** (most common mistake per capability)", "",
                  "| Capability | Mistake | Wrong answers |", "|---|---|---|"]
        lines += [f"| {c} | {lab} | {k} of {n} |" for c, lab, k, n in f["patterns"]]
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------- report
def _read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line]


def _audit_section() -> str:
    rep = Path("validation/human_audit_report.json")
    csv_path = Path("validation/human_audit.csv")
    if rep.exists():
        try:
            d = json.loads(rep.read_text())
        except json.JSONDecodeError:
            d = {}
        overall = d.get("human_accuracy", d.get("overall"))
        best = d.get("best_model_accuracy")
        head = ""
        if isinstance(overall, (int, float)):
            head = f"People answered <b>{overall * 100:.0f}%</b> of the hardest tasks correctly"
            if isinstance(best, (int, float)):
                head += f", against <b>{best * 100:.0f}%</b> for the best model"
            head += "."
        return (f"<h3>Human audit</h3><p>{head or 'A person answered a blind sample of the hardest tasks.'} "
                f"Details: <code>validation/human_audit_report.md</code>.</p>")
    if csv_path.exists():
        with csv_path.open(newline="", encoding="utf-8") as f:
            n = sum(1 for _ in csv.DictReader(f))
        return (f"<h3>Human audit</h3><p>{n} blind answers from a person on the hardest tasks are in "
                f"<code>{csv_path}</code>.</p>")
    return ""


def build_report(out: Path, mutation_dir: Path | None = None) -> Path:
    out = Path(out)
    run = json.loads((out / "run.json").read_text())
    th = json.loads((out / "thresholds.json").read_text())
    gates = json.loads((out / "gates_report.json").read_text())
    trials = _read_jsonl(out / "trials.jsonl")
    tasks = {t["task_id"]: t for t in _read_jsonl(out / "tasks.jsonl")}
    for rec in [*trials, *tasks.values()]:  # runs made on Windows store backslash paths
        rec["image_path"] = rec.get("image_path", "").replace("\\", "/")
    frontier = _read_jsonl(out / "frontier" / "frontier.jsonl")
    mut = None
    for cand in [mutation_dir, out / "mutation", Path("results/mutation")]:
        if cand and (Path(cand) / "mutation_report.json").exists():
            mut = json.loads((Path(cand) / "mutation_report.json").read_text())
            break

    is_mock = bool(run.get("mock"))
    # A model that was dropped before it finished a single staircase has nothing to plot; it is listed in the
    # "stopped part-way" note instead of filling every row with the same message.
    with_results = {r["model"] for r in th}
    model_names = [m for m in run["models"] if m in with_results or m not in (run.get("dropped_models") or {})]
    colors = {m: f"var(--m{i % len(PALETTE)})" for i, m in enumerate(model_names)}
    by_key: dict[tuple, list[dict]] = defaultdict(list)
    for t in trials:
        by_key[(t["model"], t["capability"], t["knob"])].append(t)
    th_key = {(r["model"], r["capability"], r["knob"]): r for r in th}
    dropped = run.get("dropped_models") or {}

    # Classify every (model, capability, knob) once.
    knob_rows: list[tuple[str, Any, str, Any]] = []  # (cname, cap, knob, kd)
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        sel = run.get("knobs")
        for knob, kd in cap.knobs().items():
            if not sel or knob in sel:
                knob_rows.append((cname, cap, knob, kd))
    cls = {(m, c, k): classify(th_key.get((m, c, k)), kd.n_levels, by_key.get((m, c, k), []))
           for (c, _, k, kd) in knob_rows for m in model_names}
    model_norms: dict[str, tuple[float, int]] = {}
    for m in model_names:
        vals = [cls[(m, c, k)]["norm"] for (c, _, k, _) in knob_rows if cls[(m, c, k)]["norm"] is not None]
        if vals:
            model_norms[m] = (sum(vals) / len(vals), len(vals))

    s: list[str] = []
    a = s.append

    # ---- hero ----
    kind = "Simulated models (MOCK)" if is_mock else "Real models"
    n_knobs = len(knob_rows)
    legend = "".join(
        f"<li><span class='sw' style='background:{colors[m]}'></span><b>{_esc(m)}</b> stops at line "
        f"{max(1, min(len(SNELLEN), round(model_norms[m][0] * len(SNELLEN))))} of {len(SNELLEN)}, averaged "
        f"over {model_norms[m][1]} knobs</li>" for m in model_names if m in model_norms)
    a("<header class='hero'><div class='hero-text'>"
      "<p class='brand'>Acuity</p>"
      "<h1>An eye exam for vision models</h1>"
      "<p class='lede'>Other benchmarks say a model scored 97%. Acuity turns one difficulty knob up at a time, "
      "on tasks whose answers are proven by code, until each model drops to 50% correct. That point is the "
      "model's prescription.</p>"
      f"<dl class='facts'><div><dt>Models</dt><dd>{len(model_names)}</dd></div>"
      f"<div><dt>Capabilities</dt><dd>{len(run['capabilities'])}</dd></div>"
      f"<div><dt>Knobs swept</dt><dd>{n_knobs}</dd></div>"
      f"<div><dt>Validated tasks</dt><dd>{run['accepted_tasks']}</dd></div>"
      f"<div><dt>Model answers</dt><dd>{len(trials)}</dd></div></dl>"
      f"<p class='runkind {'mock' if is_mock else 'real'}'><b>{kind}.</b> "
      + ("These are offline simulators with hidden thresholds. They prove the pipeline works end to end and that "
         "the staircase recovers known breaking points. They are not results about any real model."
         if is_mock else
         "Every answer here was returned by the model and is cached in <code>cache/responses.jsonl</code>, so "
         "the numbers can be re-scored with no API key.")
      + "</p></div>"
      f"<div class='hero-chart'>{_eye_chart(model_norms, colors)}<ul class='legend'>{legend}</ul></div>"
      "</header>")

    a("<nav aria-label='Sections'><a href='#findings'>Findings</a><a href='#rx'>Prescriptions</a><a href='#ladders'>Difficulty ladders</a>"
      "<a href='#curves'>Curves</a><a href='#validation'>Validation</a><a href='#failures'>Failures</a>"
      "<a href='#frontier'>Frontier set</a></nav><main>")

    if dropped:
        a("<aside class='note'><b>Models that stopped part-way.</b> A provider kept failing, so these were skipped "
          "after retries. Their finished answers are cached, and rerunning the same command resumes them.<ul>"
          + "".join(f"<li><b>{_esc(m)}</b>: {_esc(str(why)[:220])}</li>" for m, why in dropped.items())
          + "</ul></aside>")

    # ---- findings: where each model holds up, where it breaks early, and how it fails ----
    findings = _findings(run, model_names, knob_rows, cls, th_key, trials, tasks)
    a("<section id='findings'><h2>Findings</h2><p class='intro'>Written from this run's numbers. A knob counts "
      "as a strength when the model holds up past two thirds of its range, and as a weakness when it breaks in "
      "the first third. Each wrong answer is also compared with the scene to name the kind of mistake.</p>")
    for f in findings:
        a(f"<div class='finding'><h3><span class='sw' style='background:{colors[f['model']]}'></span>"
          f"{_esc(f['model'])}</h3><div class='fcols'>")
        for title, items in (("Holds up", f["strong"]), ("Breaks early", f["weak"])):
            body = "".join(f"<li><b>{_esc(c)}:</b> {_esc(t)}</li>" for c, t in items) or \
                "<li class='none'>Nothing in this range.</li>"
            a(f"<div><h4>{title}</h4><ul class='flist'>{body}</ul></div>")
        rows = "".join(f"<tr><td>{_esc(c)}</td><td>{_esc(lab)}</td><td class='n'>{k} of {n}</td></tr>"
                       for c, lab, k, n in f["patterns"])
        a("<div class='fwide'><h4>How it fails</h4>" + (
            f"<table class='pat'><thead><tr><th scope='col'>Capability</th><th scope='col'>Most common mistake</th>"
            f"<th scope='col' class='n'>Wrong answers</th></tr></thead><tbody>{rows}</tbody></table>"
            if rows else "<p class='small'>No wrong answers.</p>") + "</div></div></div>")
    a("<p class='small'>The same text is saved as <code>report/findings.md</code>.</p></section>")
    (out / "report").mkdir(exist_ok=True)
    (out / "report" / "findings.md").write_text(_findings_md(run, findings, is_mock), encoding="utf-8")

    # ---- prescriptions ----
    a("<section id='rx'><h2>Prescriptions</h2><p class='intro'>Each row is one difficulty knob, turned up while "
      "everything else stays at its base level. The ruler runs from the easiest level on the left to the hardest "
      "on the right. A dot marks where a model drops to 50% correct, and the bar behind it is the 90% "
      "confidence interval from a bootstrap. A chevron at an end means the model never broke, or broke at once.</p>")
    a("<div class='key'>" + "".join(f"<span><span class='sw' style='background:{colors[m]}'></span>{_esc(m)}</span>"
                                   for m in model_names) + "</div>")
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        a(f"<div class='capblock'><h3>{_esc(cap.title)}</h3><p class='use'>{_esc(cap.real_world)}</p>"
          "<table class='rx'><thead><tr><th scope='col'>Knob</th><th scope='col'>Where each model breaks</th>"
          "<th scope='col'>Prescription</th></tr></thead><tbody>")
        for (c, _, knob, kd) in knob_rows:
            if c != cname:
                continue
            rows = [(m, th_key.get((m, cname, knob), {}), cls[(m, cname, knob)]) for m in model_names]
            words = []
            for m, r, cc in rows:
                if cc["kind"] == "break":
                    v = level_to_value(kd.values, r["threshold_level"])
                    ci = r.get("ci_level") or [None, None]
                    ci_txt = ""
                    if ci[0] is not None and (cname, knob) not in CATEGORICAL:
                        lo_v, hi_v = sorted((level_to_value(kd.values, ci[0]), level_to_value(kd.values, ci[1])))
                        ci_txt = (f"<span class='ci'>90% CI {_num(lo_v)} to {_num(hi_v)}, {r['trials']} trials"
                                  f"{', not converged' if r.get('status') == 'max_trials' else ''}</span>")
                    words.append(f"<li><span class='sw' style='background:{colors[m]}'></span>Breaks at "
                                 f"<b>{_esc(edge_phrase(cname, knob, v))}</b>{ci_txt}</li>")
                else:
                    extra = f", {r['trials']} trials" if r.get("trials") else ""
                    if m in dropped and cc["kind"] == "missing":
                        cc = {"text": "Dropped: provider kept failing"}
                    words.append(f"<li><span class='sw' style='background:{colors[m]}'></span>"
                                 f"<span class='flag'>{_esc(cc['text'])}</span><span class='ci'>{extra[2:]}</span></li>")
            lo_txt, hi_txt = edge_phrase(cname, knob, kd.values[0]), edge_phrase(cname, knob, kd.values[-1])
            label = KNOB_LABEL.get((cname, knob)) or kd.description[:1].upper() + kd.description[1:]
            a(f"<tr><th scope='row'>{_esc(label)}"
              f"<span class='span'>from {_esc(lo_txt)} to {_esc(hi_txt)}</span></th>"
              f"<td>{_range_svg(kd, rows, colors)}</td><td><ul class='words'>{''.join(words)}</ul></td></tr>")
        a("</tbody></table></div>")
    # ---- spot checks: small one-knob runs kept in a sibling folder (e.g. results/flash) ----
    for sib in sorted(p for p in out.parent.iterdir() if p.is_dir() and p != out) if out.parent.exists() else []:
        if not (sib / "thresholds.json").exists() or not (sib / "run.json").exists():
            continue
        srun = json.loads((sib / "run.json").read_text())
        if srun.get("mock") != is_mock or not srun.get("knobs"):
            continue
        strials = _read_jsonl(sib / "trials.jsonl")
        items = []
        for r in json.loads((sib / "thresholds.json").read_text()):
            kd = capabilities.get(r["capability"]).knobs()[r["knob"]]
            ts = [t for t in strials if (t["model"], t["capability"], t["knob"]) == (r["model"], r["capability"], r["knob"])]
            cc = classify(r, kd.n_levels, ts)
            res = (f"breaks at <b>{_esc(edge_phrase(r['capability'], r['knob'], level_to_value(kd.values, r['threshold_level'])))}</b>"
                   if cc["kind"] == "break" else _esc(cc["text"].lower()))
            items.append(f"<li><b>{_esc(r['model'])}</b> on {_esc(r['capability'])}, {_esc(kd.description)}: {res} "
                         f"<span class='ci'>{r['trials']} trials, from <code>{_esc(sib.as_posix())}</code></span></li>")
        if items:
            a("<aside class='note spot'><b>Spot check.</b> A short run on one knob, kept separate because the "
              "model's free quota is too small for full curves.<ul>" + "".join(items) + "</ul></aside>")
    a("</section>")

    # ---- difficulty ladders ----
    a("<section id='ladders'><h2>Difficulty ladders</h2><p class='intro'>Real tasks from this run, one per level, "
      "easiest on the left. Every image passed all six gates, so even the hardest one is readable by a person. "
      "Select an image to see it full size with its question.</p>")
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        # The knob with the most levels visited makes the longest ladder.
        best = None
        for (c, _, knob, kd) in knob_rows:
            if c != cname:
                continue
            per_level: dict[int, dict] = {}
            for t in sorted((t for t in trials if t["capability"] == cname and t["knob"] == knob),
                            key=lambda t: (t["level"], t["task_id"])):
                per_level.setdefault(t["level"], t)
            if best is None or len(per_level) > len(best[2]):
                best = (knob, kd, per_level)
        if not best or not best[2]:
            continue
        knob, kd, per_level = best
        a(f"<div class='ladder'><h3>{_esc(cap.title)}</h3><p class='use'>Turning up: {_esc(kd.description)}</p>"
          "<ol class='rungs'>")
        for lv in sorted(per_level):
            t = per_level[lv]
            q = tasks.get(t["task_id"], {}).get("spec", {}).get("question", "")
            cap_txt = f"Level {lv + 1} of {kd.n_levels}: {edge_phrase(cname, knob, kd.values[lv])}."
            a(f"<li><a class='zoom' href='../{_esc(t['image_path'])}' data-cap='{_esc(cap_txt + ' ' + q)}'>"
              f"<img loading='lazy' src='../{_esc(t['image_path'])}' alt='{_esc(cap.title)}, {_esc(cap_txt)}'>"
              f"</a><span>{_esc(edge_phrase(cname, knob, kd.values[lv]))}</span></li>")
        a("</ol></div>")
    a("</section>")

    # ---- curves ----
    a("<section id='curves'><h2>Psychometric curves</h2><p class='intro'>Dots show observed accuracy at each level, "
      "sized by the number of trials. The line is the fitted logistic, and the dashed drop marks its 50% point. "
      "Under each chart is the staircase itself: one dot per answer, filled when correct. Difficulty goes up "
      "after a right answer and down after a wrong one, so the trace settles around the break.</p>"
      "<div class='curves'>")
    for (cname, cap, knob, kd) in knob_rows:
        per_model, traces = {}, []
        for m in model_names:
            ts = by_key.get((m, cname, knob), [])
            bins: dict[int, list[int]] = defaultdict(lambda: [0, 0])
            for t in ts:
                bins[t["level"]][0] += t["correct"]
                bins[t["level"]][1] += 1
            r = th_key.get((m, cname, knob), {})
            per_model[m] = {"bins": {k: tuple(v) for k, v in bins.items()},
                            "threshold": r.get("threshold_level"), "slope": r.get("slope")}
            if ts:
                traces.append(f"<div class='tr'><span class='sw' style='background:{colors[m]}'></span>"
                              f"{_trace_svg(ts, kd.n_levels, colors[m], m)}</div>")
        a(f"<figure><figcaption><b>{_esc(cap.title.split(':')[-1].strip())}</b>{_esc(kd.description)}"
          f"</figcaption>{_curve_svg(kd.values, kd.unit, per_model, colors)}"
          f"<div class='traces'>{''.join(traces)}</div></figure>")
    a("</div></section>")

    # ---- validation ----
    a("<section id='validation'><h2>Why every answer is right</h2><p class='intro'>No model writes an answer. "
      "Code computes it from the scene spec before any image exists. Then a task ships only if it passes all "
      "six gates. Every rejection is logged with its reason in <code>rejections.jsonl</code>.</p>")
    gate_desc = {
        "rederive": "A second, independent solver reads only the rendered page (geometry, colour, text) and must "
                    "reach the same answer.",
        "legibility": "Everything the question depends on meets pixel-size, contrast and visibility floors.",
        "unambiguous": "The right answer is further from the nearest wrong one than the scoring tolerance.",
        "needs_image": "A text-only model given just the question must get it wrong.",
        "look_invariant": "The same scene in an opposite-luminance theme gives the same answer.",
        "not_duplicate": "The perceptual hash is far from every accepted task with the same answer.",
    }
    a("<div class='funnels'>")
    for c in run["capabilities"]:
        g = gates[c]
        cand, acc = g["candidates"], g["accepted"]
        pct = 100 * acc / max(1, cand)
        rej = ", ".join(f"{v} by {k}" for k, v in sorted(g["rejected_by_gate"].items(), key=lambda kv: -kv[1]) if v)
        a(f"<div class='funnel'><p><b>{_esc(capabilities.get(c).title)}</b></p>"
          f"<div class='bar' role='img' aria-label='{acc} of {cand} accepted'><span style='width:{pct:.1f}%'></span>"
          f"</div><p class='small'>{acc} of {cand} candidates shipped"
          f"{'; rejected ' + _esc(rej) if rej else ''}</p></div>")
    a("</div><table class='gates'><thead><tr><th scope='col'>Gate</th><th scope='col'>What it checks</th>"
      + "".join(f"<th scope='col' class='n'>{_esc(c)}</th>" for c in run["capabilities"])
      + "</tr></thead><tbody>")
    for gname, desc in gate_desc.items():
        a(f"<tr><th scope='row'><code>{gname}</code></th><td>{desc}</td>" + "".join(
            f"<td class='n'>{gates[c]['rejected_by_gate'].get(gname, 0) or '<span class=zero>0</span>'}</td>"
            for c in run["capabilities"]) + "</tr>")
    a("</tbody><tfoot><tr><th scope='row' colspan='2'>Shipped of candidates</th>" + "".join(
        f"<td class='n'>{gates[c]['accepted']} / {gates[c]['candidates']}</td>" for c in run["capabilities"])
      + "</tr></tfoot></table>")
    if mut:
        a(f"<h3>Mutation test: {mut['caught']} of {mut['total']} planted bugs caught</h3><p class='intro'>To prove "
          "the gates catch real mistakes, we plant realistic bugs in the generators and check that the gate "
          "designed for each one rejects the tasks it produces. Unmutated generators pass, so the gates "
          "discriminate rather than reject everything.</p>"
          "<table class='mut'><thead><tr><th scope='col'>Planted bug</th><th scope='col'>Designed gate</th>"
          "<th scope='col' class='n'>Rejected</th><th scope='col'>Result</th></tr></thead><tbody>")
        for r in mut["mutants"]:
            ok = r["caught"]
            a(f"<tr><td>{_esc(r['bug'])}</td><td><code>{r['expected_gate']}</code></td>"
              f"<td class='n'>{r['rejected']} / {r['n']}</td>"
              f"<td><span class='{'pass' if ok else 'fail'}'>{'Caught' if ok else 'Missed'}</span></td></tr>")
        a("</tbody></table>")
    a(_audit_section())
    a("</section>")

    # ---- failure gallery ----
    wrong = sorted((t for t in trials if not t["correct"]), key=lambda t: (-t["level"], t["model"], t["task_id"]))
    seen: set[str] = set()
    queues: dict[str, list[dict]] = defaultdict(list)
    for t in wrong:
        if t["task_id"] not in seen:
            seen.add(t["task_id"])
            queues[t["capability"]].append(t)
    picked: list[dict] = []
    while len(picked) < 12 and any(queues.values()):
        for c in run["capabilities"]:
            if queues.get(c) and len(picked) < 12:
                picked.append(queues[c].pop(0))
    gal = []
    for t in picked:
        q = tasks.get(t["task_id"], {}).get("spec", {}).get("question", "")
        said = _fmt(t["parsed"]) if t["parsed"] is not None else "no usable answer"
        cap_txt = f"{t['model']} answered {said}; the answer is {_fmt(t['truth'])}. {q}"
        gal.append(f"<figure class='miss'><a class='zoom' href='../{_esc(t['image_path'])}' "
                   f"data-cap='{_esc(cap_txt)}'><img loading='lazy' src='../{_esc(t['image_path'])}' "
                   f"alt='{_esc(t['capability'])} task'></a><figcaption><span class='said'>{_esc(t['model'])} "
                   f"said <b>{_esc(said)}</b></span><span class='truth'>Answer <b>{_esc(_fmt(t['truth']))}</b></span>"
                   f"<span class='where'>{_esc(t['capability'])}, {_esc(t['knob'])} level {t['level'] + 1}</span>"
                   f"</figcaption></figure>")
    a("<section id='failures'><h2>Failures at the edge</h2><p class='intro'>The hardest-level mistakes, each on a "
      "task that passed all six gates, so the model is wrong and the answer key is not.</p>"
      f"<div class='gallery'>{''.join(gal) or '<p>No wrong answers in this run.</p>'}</div></section>")

    # ---- frontier + variation ----
    a(f"<section id='frontier'><h2>Frontier set</h2><p class='intro'><b>{len(frontier)}</b> validated tasks that "
      "every model that saw them got wrong, exported to <code>frontier/frontier.jsonl</code> with their images. "
      "Each has a code-proven answer, which makes it evaluation or RLVR training data right at the edge of what "
      "today's models can see.</p>")
    var: dict[str, int] = defaultdict(int)
    themes_used: dict[str, set] = defaultdict(set)
    for tk in tasks.values():
        sp = tk["spec"]
        var[sp["capability"]] += 1
        themes_used[sp["capability"]].add(sp["theme"])
    a("<h3>Variation</h3><table class='var'><thead><tr><th scope='col'>Capability</th><th scope='col'>Knobs "
      "(levels)</th><th scope='col' class='n'>Themes</th><th scope='col' class='n'>Tasks</th></tr></thead><tbody>")
    for cname in run["capabilities"]:
        cap = capabilities.get(cname)
        knobs = ", ".join(f"{k} ({d.n_levels})" for k, d in cap.knobs().items())
        a(f"<tr><td><b>{_esc(cap.title)}</b><br><span class='small'>{_esc(cap.real_world)}</span></td>"
          f"<td>{_esc(knobs)}</td><td class='n'>{len(themes_used[cname])} / {len(THEMES)}</td>"
          f"<td class='n'>{var[cname]}</td></tr>")
    a("</tbody></table></section></main>")
    cfg = json.dumps({k: run.get(k) for k in ("seed", "max_trials", "reversals", "blind_model")})
    a(f"<footer><p>Rebuild every number here with no API key: <code>make reproduce</code> replays the run from "
      f"<code>cache/responses.jsonl</code> and checks each output file against <code>manifest.json</code>.</p>"
      f"<p>Run settings <code>{_esc(cfg)}</code></p></footer>")
    a("<dialog id='zoom' aria-label='Task image'><form method='dialog'><button aria-label='Close'>Close</button>"
      "</form><img alt=''><p></p></dialog>")

    m_light = "".join(f"--m{i}:{c};" for i, c in enumerate(PALETTE))
    m_dark = "".join(f"--m{i}:{c};" for i, c in enumerate(PALETTE_DARK))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Acuity report{' (MOCK)' if is_mock else ''}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:ital,wght@0,400;0,700;1,400&display=swap" rel="stylesheet">
<style>{CSS.replace("/*MLIGHT*/", m_light).replace("/*MDARK*/", m_dark)}</style></head>
<body>{''.join(s)}<script>{JS}</script></body></html>"""
    rdir = out / "report"
    rdir.mkdir(exist_ok=True)
    (rdir / "index.html").write_text(page, encoding="utf-8")
    return rdir / "index.html"


# Exam-room palette: cool paper, navy ink, the red line of a Snellen chart. Type: Atkinson Hyperlegible, a face
# drawn by the Braille Institute for readers with low vision, falling back to the system face offline.
CSS = """
:root{--paper:#F2F5F4;--sheet:#FBFCFC;--ink:#14232E;--soft:#55666F;--rule:#C8D2D1;--faint:#E3E9E8;
--rx:#B3262F;--ok:#11734F;--warn:#8A5A00;/*MLIGHT*/
--font:"Atkinson Hyperlegible",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--paper:#0D1820;--sheet:#13212B;--ink:#E4ECEE;--soft:#97A8B0;
--rule:#2A3B46;--faint:#1A2A35;--rx:#FF6F78;--ok:#4FCB9B;--warn:#F2C14E;/*MDARK*/color-scheme:dark}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:400 16px/1.55 var(--font);
font-variant-numeric:tabular-nums;-webkit-text-size-adjust:100%}
a{color:inherit}
:focus-visible{outline:3px solid var(--m0);outline-offset:2px;border-radius:2px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.86em;background:var(--faint);
padding:.05em .3em;border-radius:3px}
.hero,main,nav,footer{max-width:1180px;margin:0 auto;padding-left:24px;padding-right:24px}
.hero{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:56px;padding-top:56px;padding-bottom:48px;
align-items:start}
.brand{font-weight:700;letter-spacing:.02em;margin:0 0 28px;font-size:18px;display:flex;align-items:center;gap:10px}
.brand::before{content:"";width:22px;height:22px;border-radius:50%;border:3px solid var(--ink);
box-shadow:inset 0 0 0 4px var(--paper),inset 0 0 0 9px var(--ink)}
h1{font-size:clamp(38px,5.4vw,64px);line-height:1.02;margin:0 0 22px;font-weight:700;letter-spacing:-.015em;
max-width:13ch}
.lede{font-size:19px;line-height:1.5;max-width:34em;margin:0 0 28px;color:var(--ink)}
.facts{display:grid;grid-template-columns:repeat(5,auto);justify-content:start;gap:0 26px;margin:0 0 26px;
border-top:1px solid var(--rule);padding-top:12px}
.facts dt{font-size:13px;color:var(--soft)}.facts dd{margin:0;font-size:26px;font-weight:700;line-height:1.2}
.runkind{max-width:36em;font-size:15px;padding:12px 16px;border-left:4px solid var(--ok);background:var(--sheet);margin:0}
.runkind.mock{border-left-color:var(--warn)}
.chart-card{background:var(--sheet);border:1px solid var(--rule);border-radius:6px;padding:26px 24px 20px;
text-align:center;color:var(--ink)}
.row{position:relative;display:flex;align-items:center;justify-content:center;min-height:18px;padding:2px 0}
.row .ln{position:absolute;left:0;font-size:12px;color:var(--soft)}
.letters{font-weight:700;letter-spacing:.18em;line-height:1.18;white-space:nowrap;padding-left:.18em}
.rxline{position:relative;height:0;border-top:2.5px solid var(--c);margin:5px -24px 5px 18px}
.rxline span{position:absolute;right:24px;top:-11px;background:var(--sheet);color:var(--c);font-size:12.5px;
font-weight:700;padding:0 6px;line-height:20px}
.legend{list-style:none;padding:0;margin:14px 0 0;font-size:14.5px;color:var(--soft)}
.legend li{margin:4px 0}.legend b{color:var(--ink)}
.sw{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:7px;vertical-align:-1px;flex:none}
nav{display:flex;flex-wrap:wrap;gap:6px 22px;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule);
padding-top:12px;padding-bottom:12px;position:sticky;top:0;background:var(--paper);z-index:5;font-size:15px}
nav a{text-decoration:none;color:var(--soft)}nav a:hover{color:var(--ink);text-decoration:underline}
main{padding-bottom:40px}
section{padding-top:56px;scroll-margin-top:56px}
h2{font-size:32px;line-height:1.1;margin:0 0 12px;font-weight:700;letter-spacing:-.01em}
h3{font-size:20px;margin:36px 0 4px;font-weight:700}
.intro{max-width:44em;color:var(--soft);margin:0 0 20px}
.use{margin:0 0 14px;color:var(--soft);font-size:14.5px}
.small{font-size:13.5px;color:var(--soft);margin:4px 0 0}
.note{margin:32px 0 0;padding:14px 18px;border-left:4px solid var(--warn);background:var(--sheet);max-width:60em}
.note ul{margin:6px 0 0;padding-left:20px;font-size:14.5px}
.key{display:flex;flex-wrap:wrap;gap:18px;font-size:14.5px;margin:0 0 4px}
.key>span{display:inline-flex;align-items:center}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;vertical-align:top;padding:12px 12px 12px 0;border-bottom:1px solid var(--faint)}
thead th{font-size:13px;color:var(--soft);font-weight:400;border-bottom:1px solid var(--rule);padding-top:4px}
.n{text-align:right;white-space:nowrap}
table.rx th[scope=row]{width:26%;font-weight:700}
table.rx td:nth-child(2){width:38%}
.span{display:block;font-weight:400;font-size:13.5px;color:var(--soft);margin-top:2px}
.ruler{width:100%;max-width:380px;height:auto;display:block}
.ruler .track{fill:var(--faint)}.ruler .tickline{stroke:var(--paper);stroke-width:1.5}
.ruler .tick{fill:var(--soft);font:12px var(--font)}
.words{list-style:none;margin:0;padding:0}.words li{margin:0 0 10px;padding-left:18px;position:relative}
.words .sw{position:absolute;left:0;top:.42em}
.ci{display:block;font-size:13px;color:var(--soft)}
.flag{font-style:italic}
.ladder{margin-top:8px}
.rungs{list-style:none;margin:0;padding:0 0 10px;display:grid;grid-auto-flow:column;grid-auto-columns:minmax(150px,1fr);
gap:12px;overflow-x:auto;scroll-snap-type:x mandatory}
.rungs li{scroll-snap-align:start;font-size:13px;color:var(--soft)}
.rungs a{display:block;border:1px solid var(--rule);border-radius:4px;overflow:hidden;background:var(--sheet)}
.rungs img{display:block;width:100%;aspect-ratio:4/3;object-fit:cover;object-position:center}
.rungs span{display:block;margin-top:6px;line-height:1.35}
.rungs li:first-child span::before{content:"Easiest: ";color:var(--ink)}
.rungs li:last-child span::before{content:"Hardest: ";color:var(--rx)}
.curves{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:36px 32px}
figure{margin:0}
.curves figcaption{font-size:14.5px;margin-bottom:6px;color:var(--soft)}.curves figcaption b{color:var(--ink);display:block}
.chart{width:100%;height:auto;display:block}.chart .grid{stroke:var(--faint)}
.chart .half{stroke:var(--rule);stroke-dasharray:2 3}
.chart text{fill:var(--soft);font:11px var(--font)}
.traces{display:flex;flex-direction:column;gap:2px;margin-top:4px}.tr{display:flex;align-items:center}
.trace{width:100%;max-width:260px;height:auto}
.funnels{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:20px 28px;margin:0 0 28px}
.funnel p{margin:0 0 6px;font-size:14.5px}.funnel .small{margin-top:6px}
.bar{height:10px;background:var(--faint);border-radius:5px;overflow:hidden}
.bar span{display:block;height:100%;background:var(--ok)}
.gates th[scope=row]{white-space:nowrap;font-weight:400}
.zero{color:var(--rule)}
tfoot th,tfoot td{font-weight:700;border-bottom:0;border-top:1px solid var(--rule)}
.pass{color:var(--ok);font-weight:700}.fail{color:var(--rx);font-weight:700}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:24px 20px}
.gallery a{display:block;border:1px solid var(--rule);border-radius:4px;overflow:hidden;background:var(--sheet)}
.gallery img{display:block;width:100%;aspect-ratio:4/3;object-fit:cover}
.gallery figcaption{margin-top:8px;display:grid;gap:1px;font-size:14px}
.said b{color:var(--rx)}.truth b{color:var(--ok)}.where{color:var(--soft);font-size:13px}
.var td{font-size:14.5px}
footer{border-top:1px solid var(--rule);padding-top:20px;padding-bottom:56px;color:var(--soft);font-size:14px}
footer p{max-width:60em}
dialog{border:0;padding:0;max-width:min(94vw,1000px);background:var(--sheet);color:var(--ink);border-radius:6px}
dialog::backdrop{background:rgba(8,16,22,.78)}
dialog img{display:block;max-width:100%;max-height:78vh;margin:0 auto}
dialog p{margin:0;padding:12px 18px 16px;font-size:15px;max-width:60em}
dialog form{position:absolute;right:10px;top:10px}
dialog button{font:700 14px var(--font);background:var(--ink);color:var(--paper);border:0;border-radius:4px;
padding:8px 14px;cursor:pointer}
@media (max-width:860px){
 .hero{grid-template-columns:1fr;gap:36px;padding-top:32px}
 .hero,main,nav,footer{padding-left:16px;padding-right:16px}
 table.rx thead{display:none}
 table.rx,table.rx tbody,table.rx tr,table.rx th,table.rx td{display:block;width:auto!important;border:0;padding:0}
 table.rx tr{padding:16px 0;border-bottom:1px solid var(--faint)}
 table.rx td{margin-top:10px}
 .gates td:nth-child(2){min-width:200px}
 .tablewrap{overflow-x:auto}
 h2{font-size:27px}
 .lede{font-size:17px}
 .facts{grid-template-columns:repeat(3,auto);gap:10px 22px}.facts dd{font-size:23px}
}
@media (max-width:860px){.gates,.mut,.var{display:block;overflow-x:auto}}
.finding{margin:26px 0 8px;padding-top:4px}.finding h3{margin:0 0 10px;display:flex;align-items:center}
.fcols{display:grid;grid-template-columns:1fr 1fr;gap:8px 40px}.fwide{grid-column:1 / -1}
.fcols h4{font-size:15px;margin:10px 0 6px;color:var(--soft);font-weight:400}
.flist{margin:0;padding-left:18px}.flist li{margin:0 0 6px;max-width:38em}.flist .none{list-style:none;margin-left:-18px;color:var(--soft)}
@media (max-width:860px){.fcols{grid-template-columns:1fr}.pat{display:block;overflow-x:auto}}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto}}
@media print{nav{position:static}.rungs{grid-auto-flow:row;grid-template-columns:repeat(4,1fr)}}
"""

JS = """
(function(){var d=document.getElementById('zoom');if(!d||!d.showModal)return;var im=d.querySelector('img'),
p=d.querySelector('p');document.addEventListener('click',function(e){var a=e.target.closest('a.zoom');if(!a)return;
e.preventDefault();im.src=a.getAttribute('href');im.alt=a.querySelector('img').alt;p.textContent=a.dataset.cap||'';
d.showModal();});d.addEventListener('click',function(e){if(e.target===d)d.close();});})();
"""
