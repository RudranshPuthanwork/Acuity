"""Capability 1: precise reading of an analog gauge (instrument panels, dashboards).

Knobs (one swept at a time, others at base level):
  divisions   number of minor divisions on the dial -> tick spacing in px shrinks, precision demanded rises
  label_every label only every k-th major tick -> the model must interpolate
  needle_gap  px between the needle tip and the tick ring -> the model must project the needle
"""
from __future__ import annotations

import math
import random
from typing import Any

from acuity.capabilities.base import Capability
from acuity.schema import KnobDef, TaskSpec

MAJORS = 10


def _fmt(v: float) -> str:
    return f"{v:g}" if abs(v - round(v)) > 1e-9 else str(int(round(v)))


class Gauge(Capability):
    name = "gauge"
    title = "Precise reading: analog gauge"
    real_world = "Instrument panels, industrial HMIs, dashboards, scanned meters"
    width = 640
    height = 480

    def knobs(self) -> dict[str, KnobDef]:
        return {
            "divisions": KnobDef("divisions", "minor divisions on the dial", [10, 20, 40, 50, 100, 150, 200, 250],
                                 unit="divisions", base_level=1),
            "label_every": KnobDef("label_every", "label every k-th major tick", [1, 2, 5, 10], unit="majors",
                                   base_level=0),
            "needle_gap": KnobDef("needle_gap", "gap between needle tip and ticks", [0, 12, 24, 40, 60, 80, 100, 120],
                                  unit="px", base_level=0),
        }

    # ---------------- spec + answer ----------------
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        k = self.knobs()
        divisions = k["divisions"].value(levels["divisions"])
        vmax = rng.choice([10, 20, 50, 100, 200, 500, 1000])
        sweep = rng.choice([270, 240, 180])
        tick_index = rng.randrange(1, divisions)  # never on the end stops
        data = {
            "vmin": 0,
            "vmax": vmax,
            "divisions": divisions,
            "tick_index": tick_index,
            "sweep": sweep,
            "label_every": k["label_every"].value(levels["label_every"]),
            "needle_gap": k["needle_gap"].value(levels["needle_gap"]),
            "unit": rng.choice(["psi", "bar", "rpm", "°C", "kPa", "V"]),
            "radius": rng.choice([180, 195, 205]),
        }
        spec = TaskSpec(
            capability=self.name, seed=seed, knobs=dict(levels), data=data,
            question=(f"Read the analog gauge. What value (in {data['unit']}) does the needle point to? "
                      "Give the most precise reading the scale allows."),
            answer_type="number", answer=None, theme=theme,
        )
        spec.answer = self.answer(spec)
        step = (data["vmax"] - data["vmin"]) / divisions
        spec.tolerance = round(step * 0.5 - 1e-9, 9)  # must land on the right minor tick
        return spec

    def answer(self, spec: TaskSpec) -> float:
        d = spec.data
        step = (d["vmax"] - d["vmin"]) / d["divisions"]
        return round(d["vmin"] + d["tick_index"] * step, 6)

    # ---------------- render ----------------
    def _geom(self, d: dict[str, Any]) -> tuple[float, float, float, float]:
        cx, cy, R = self.width / 2, 260.0, float(d["radius"])
        start = 90 + d["sweep"] / 2  # degrees, measured CCW from +x
        return cx, cy, R, start

    def render_body(self, spec: TaskSpec) -> str:
        d = spec.data
        cx, cy, R, start = self._geom(d)
        n = d["divisions"]
        per_major = n // MAJORS
        parts = [f'<svg width="{self.width}" height="{self.height}" xmlns="http://www.w3.org/2000/svg">',
                 f'<circle cx="{cx}" cy="{cy}" r="{R + 18}" fill="var(--panel)" stroke="var(--muted)" stroke-width="2"/>']
        for i in range(n + 1):
            ang = math.radians(start - d["sweep"] * i / n)
            is_major = per_major == 0 or i % max(per_major, 1) == 0
            ln = 18 if is_major else 9
            x1, y1 = cx + R * math.cos(ang), cy - R * math.sin(ang)
            x2, y2 = cx + (R - ln) * math.cos(ang), cy - (R - ln) * math.sin(ang)
            w = 2.2 if is_major else 1.1
            parts.append(f'<line data-ac="tick" x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                         f'stroke="var(--fg)" stroke-width="{w}"/>')
            major_idx = i // max(per_major, 1)
            if is_major and major_idx % d["label_every"] == 0:
                val = d["vmin"] + (d["vmax"] - d["vmin"]) * i / n
                lx, ly = cx + (R - 38) * math.cos(ang), cy - (R - 38) * math.sin(ang)
                parts.append(f'<text data-ac="label" x="{lx:.2f}" y="{ly:.2f}" text-anchor="middle" '
                             f'dominant-baseline="central" font-size="14" fill="var(--fg)">{_fmt(val)}</text>')
        # needle
        ang = math.radians(start - d["sweep"] * d["tick_index"] / n)
        tip = R - 2 - d["needle_gap"]
        nx, ny = cx + tip * math.cos(ang), cy - tip * math.sin(ang)
        tx, ty = cx - 22 * math.cos(ang), cy + 22 * math.sin(ang)
        parts.append(f'<line data-ac="needle" x1="{tx:.2f}" y1="{ty:.2f}" x2="{nx:.2f}" y2="{ny:.2f}" '
                     f'stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>')
        parts.append(f'<circle data-ac="hub" cx="{cx}" cy="{cy}" r="9" fill="var(--fg)"/>')
        parts.append(f'<text x="{cx}" y="{cy + 70}" text-anchor="middle" font-size="18" fill="var(--muted)">'
                     f'{d["unit"]}</text>')
        parts.append("</svg>")
        return "".join(parts)

    # ---------------- independent solver ----------------
    def rederive(self, dom: dict[str, Any], question: str = "") -> float | None:
        els = [e for e in dom["elements"] if e["display"] != "none" and e["visibility"] != "hidden"]
        needle = next((e for e in els if e["kind"] == "needle"), None)
        hub = next((e for e in els if e["kind"] == "hub"), None)
        ticks = [e for e in els if e["kind"] == "tick"]
        labels = [e for e in els if e["kind"] == "label"]
        if not (needle and hub and ticks and len(labels) >= 2):
            return None
        cx = hub["bbox"]["x"] + hub["bbox"]["w"] / 2
        cy = hub["bbox"]["y"] + hub["bbox"]["h"] / 2

        def angle(x: float, y: float) -> float:
            # clockwise angle from the needle-independent reference (+x axis), in [0, 360)
            return math.degrees(math.atan2(-(y - cy), x - cx)) % 360

        def a(e: dict, which: str) -> tuple[float, float]:
            at = e["attrs"]
            return float(at[f"x{which}"]), float(at[f"y{which}"])

        tick_angles = []
        for t in ticks:
            (x1, y1), (x2, y2) = a(t, "1"), a(t, "2")
            length = math.hypot(x2 - x1, y2 - y1)
            outer = (x1, y1) if math.hypot(x1 - cx, y1 - cy) > math.hypot(x2 - cx, y2 - cy) else (x2, y2)
            tick_angles.append((angle(*outer), length))
        # order ticks clockwise starting from the largest gap (the dial's open bottom)
        tick_angles.sort(key=lambda t: t[0])
        angs = [t[0] for t in tick_angles]
        gaps = [((angs[(i + 1) % len(angs)] - angs[i]) % 360, i) for i in range(len(angs))]
        _, gi = max(gaps)
        start_i = (gi + 1) % len(angs)  # CCW-most tick after the gap = scale start? (we go clockwise)
        ordered = [tick_angles[(start_i + j) % len(angs)] for j in range(len(angs))]
        ordered.reverse()  # clockwise from the start of scale (CCW-most end) to the end
        # needle angle: from hub towards far endpoint
        (x1, y1), (x2, y2) = a(needle, "1"), a(needle, "2")
        far = (x2, y2) if math.hypot(x2 - cx, y2 - cy) > math.hypot(x1 - cx, y1 - cy) else (x1, y1)
        na = angle(*far)

        def adiff(p: float, q: float) -> float:
            return abs((p - q + 180) % 360 - 180)

        ni = min(range(len(ordered)), key=lambda i: adiff(ordered[i][0], na))
        self._last_needle_offset = adiff(ordered[ni][0], na)
        self._last_tick_gap = min(adiff(ordered[i][0], ordered[i + 1][0]) for i in range(len(ordered) - 1))
        # labels -> tick index by angle, then least-squares value = m * index + b
        pts = []
        for lb in labels:
            lx = lb["bbox"]["x"] + lb["bbox"]["w"] / 2
            ly = lb["bbox"]["y"] + lb["bbox"]["h"] / 2
            li = min(range(len(ordered)), key=lambda i: adiff(ordered[i][0], angle(lx, ly)))
            try:
                pts.append((li, float(lb["text"])))
            except ValueError:
                continue
        if len(pts) < 2:
            return None
        n = len(pts)
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        sxx = sum((p[0] - mx) ** 2 for p in pts)
        if sxx == 0:
            return None
        m = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
        b = my - m * mx
        return round(m * ni + b, 6)

    def legibility(self, spec: TaskSpec, dom: dict[str, Any]) -> list[str]:
        issues = []
        d = spec.data
        R = d["radius"]
        spacing_px = math.radians(d["sweep"]) * R / d["divisions"]
        if spacing_px < 3.0:
            issues.append(f"tick spacing {spacing_px:.2f}px < 3px floor")
        from acuity.render import contrast

        bg = dom.get("body_bg", "")
        for e in dom["elements"]:
            if e["kind"] == "label" and e["font_px"] < 10:
                issues.append(f"label font {e['font_px']}px < 10px")
            if e["kind"] in ("tick", "needle") and contrast(e["stroke"], bg) < 3.0:
                # ticks sit on the dial panel, check against panel too via body bg proxy
                issues.append(f"{e['kind']} contrast {contrast(e['stroke'], bg):.2f} < 3")
                break
        labels = [e for e in dom["elements"] if e["kind"] == "label"]
        if len(labels) < 2:
            issues.append("fewer than 2 labels: scale cannot be read")
        return issues

    def ambiguity(self, spec: TaskSpec, rederived: Any) -> str | None:
        off = getattr(self, "_last_needle_offset", 0.0)
        gap = getattr(self, "_last_tick_gap", 1.0)
        if gap and off > 0.25 * gap:
            return f"needle sits {off / gap:.2f} tick-gaps from the nearest tick (> 0.25)"
        return None
