"""Capability 3: counting under clutter (retail shelves, inventory, inspection).

Target: fruit of a named colour WITH a green leaf. Look-alikes: same colour without a leaf, and
leafed fruit in a nearby hue. Knobs:
  count       number of targets
  overlap     items packed closer, partially occluding each other
  similarity  hue distance between targets and look-alike distractors shrinks
  item_size   item diameter in px shrinks
"""
from __future__ import annotations

import colorsys
import random
from typing import Any

from acuity.capabilities.base import Capability
from acuity.schema import KnobDef, TaskSpec

# Public colour vocabulary: what a colour name means. Shared by the question and the solver the same
# way a person shares the meaning of "red" with whoever wrote the question.
COLOR_HUES = {"red": 0.0, "blue": 215.0, "purple": 285.0}
LEAF = "#2e7d32"


def hsl_hex(h: float, s: float = 0.68, l: float = 0.50) -> str:
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def hex_hue(css: str) -> float | None:
    """Hue in degrees, or None for greys (no perceptible hue)."""
    from acuity.render import parse_rgb

    rgb = parse_rgb(css)
    if rgb is None:
        return None
    h, _l, s = colorsys.rgb_to_hls(*(c / 255.0 for c in rgb))
    return None if s < 0.2 else h * 360.0


def hue_dist(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


class Counting(Capability):
    name = "counting"
    title = "Counting under clutter: shelf items"
    real_world = "Retail shelf audits, inventory, cell counts, visual inspection"
    width = 720
    height = 480

    def knobs(self) -> dict[str, KnobDef]:
        return {
            # base 3 items: the gemini-flash-lite pilot already breaks between 3 and 5 (it counts leafless
            # look-alikes), so a base of 8 left overlap/similarity/item_size failing at their easiest level
            "count": KnobDef("count", "number of target items", [3, 5, 8, 12, 16, 20, 25, 30, 36], unit="items",
                             base_level=0),
            "overlap": KnobDef("overlap", "fraction of item width overlapped by neighbours",
                               [0.0, 0.1, 0.18, 0.25, 0.3], unit="", base_level=0),
            "similarity": KnobDef("similarity", "hue distance to look-alikes", [180, 90, 50, 32, 22, 16],
                                  unit="deg", base_level=1),
            "item_size": KnobDef("item_size", "item diameter", [40, 35, 30, 26, 22, 18, 14, 11], unit="px",
                                 base_level=3),
        }

    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        k = self.knobs()
        count = k["count"].value(levels["count"])
        overlap = k["overlap"].value(levels["overlap"])
        delta = k["similarity"].value(levels["similarity"])
        size = k["item_size"].value(levels["item_size"])
        cname = rng.choice(sorted(COLOR_HUES))
        hue = COLOR_HUES[cname]
        n_lookalike_hue = max(3, round(count * 0.5))
        n_no_leaf = max(2, round(count * 0.3))
        kinds = (["target"] * count + ["hue"] * n_lookalike_hue + ["noleaf"] * n_no_leaf)
        rng.shuffle(kinds)
        pitch = size * (1.0 - overlap) + (4 if overlap == 0 else 0)
        n_shelves = 4
        usable = self.width - 70
        shelves = [kinds[i::n_shelves] for i in range(n_shelves)]  # spread evenly over the shelves
        items = []
        for shelf, row in enumerate(shelves):
            need = len(row) * pitch
            if need > usable:
                raise ValueError("scene does not fit; lower count or size")
            slack = usable - need
            # random gaps split the row into clusters; overlap applies inside a cluster
            cuts = sorted(rng.uniform(0, slack) for _ in range(len(row) + 1))
            gaps = [cuts[0]] + [cuts[i] - cuts[i - 1] for i in range(1, len(cuts))]
            gaps = [g if rng.random() < 0.35 or i == 0 else 0.0 for i, g in enumerate(gaps)]
            x = 35.0
            y_floor = 105 + shelf * 105
            for kind, gap in zip(row, gaps):
                x += gap
                cx = x + size / 2
                fill = hsl_hex(hue + delta * rng.choice([-1, 1])) if kind == "hue" else hsl_hex(hue)
                items.append({"kind": kind, "x": round(cx, 2), "y": round(y_floor - size / 2 - 1, 2),
                              "r": size / 2, "fill": fill, "leaf": kind != "noleaf", "z": rng.random()})
                x += pitch
        items.sort(key=lambda it: it["z"])  # random paint order = random occlusion
        data = {"color": cname, "items": items, "size": size, "overlap": overlap, "delta": delta}
        spec = TaskSpec(
            capability=self.name, seed=seed, knobs=dict(levels), data=data,
            question=(f"How many {cname} fruits that have a green leaf are on the shelves? "
                      f"Do not count {cname} fruits without a leaf, or fruits of any other colour."),
            answer_type="integer", answer=None, tolerance=0, theme=theme,
        )
        spec.answer = self.answer(spec)
        return spec

    def answer(self, spec: TaskSpec) -> int:
        hue = COLOR_HUES[spec.data["color"]]
        return sum(1 for it in spec.data["items"]
                   if it["leaf"] and hue_dist(hex_hue(it["fill"]) or 0, hue) < 1.0 and not it.get("hidden"))

    def render_body(self, spec: TaskSpec) -> str:
        parts = [f'<svg width="{self.width}" height="{self.height}" xmlns="http://www.w3.org/2000/svg">']
        for s in range(4):
            y = 105 + s * 105
            parts.append(f'<rect x="14" y="{y}" width="{self.width - 28}" height="9" rx="2" fill="var(--muted)"/>')
        for it in spec.data["items"]:
            r = it["r"]
            style = ' style="visibility:hidden"' if it.get("hidden") else ""
            parts.append(f'<g{style}>')
            parts.append(f'<circle data-ac="fruit" data-ac-sample="1" cx="{it["x"]}" cy="{it["y"]}" r="{r}" '
                         f'fill="{it["fill"]}" stroke="rgba(0,0,0,0.35)" stroke-width="1"/>')
            if it["leaf"]:
                lx, ly = it["x"] + r * 0.35, it["y"] - r * 0.95
                parts.append(f'<ellipse data-ac="leaf" data-ac-sample="1" cx="{lx:.2f}" cy="{ly:.2f}" rx="{max(r * 0.42, 2.5):.2f}" '
                             f'ry="{max(r * 0.22, 1.6):.2f}" fill="{LEAF}" transform="rotate(-30 {lx:.2f} {ly:.2f})"/>')
            parts.append("</g>")
        parts.append("</svg>")
        return "".join(parts)

    def rederive(self, dom: dict[str, Any], question: str = "") -> int | None:
        cname = next((c for c in COLOR_HUES if f" {c} " in f" {question} "), None)
        if cname is None:
            return None
        hue = COLOR_HUES[cname]
        visible = [e for e in dom["elements"]
                   if e["visibility"] != "hidden" and e["display"] != "none" and e["opacity"] > 0.2]
        fruits = [e for e in visible if e["kind"] == "fruit" and (e["visible_frac"] or 0) >= 0.3]
        leaves = [e for e in visible if e["kind"] == "leaf" and (e["visible_frac"] or 0) >= 0.3]
        n = 0
        for f in fruits:
            h = hex_hue(f["fill"])
            if h is None or hue_dist(h, hue) > 6.0:
                continue
            b = f["bbox"]
            fx, fy, r = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2, b["w"] / 2
            # a leaf belongs to the fruit whose top it sits on (upper-right stem position)
            has_leaf = any(
                -0.3 * r <= (lf["bbox"]["x"] + lf["bbox"]["w"] / 2) - fx <= 0.9 * r
                and -1.4 * r <= (lf["bbox"]["y"] + lf["bbox"]["h"] / 2) - fy <= -0.5 * r
                for lf in leaves
            )
            n += has_leaf
        return n

    def legibility(self, spec: TaskSpec, dom: dict[str, Any]) -> list[str]:
        issues = []
        if spec.data["size"] < 10:
            issues.append(f"item size {spec.data['size']}px < 10px floor")
        if spec.data["delta"] < 12:
            issues.append(f"look-alike hue distance {spec.data['delta']} deg < 12 deg floor")
        fruits = [e for e in dom["elements"] if e["kind"] == "fruit"]
        hidden = sum(1 for e in fruits if (e["visible_frac"] or 0) < 0.5 and e["visibility"] != "hidden")
        if hidden:
            issues.append(f"{hidden} fruit(s) less than 50% visible")
        leaves = [e for e in dom["elements"] if e["kind"] == "leaf" and e["visibility"] != "hidden"]
        covered = sum(1 for e in leaves if (e["visible_frac"] or 0) < 0.5)
        if covered:
            issues.append(f"{covered} leaf/leaves less than 50% visible")
        return issues
