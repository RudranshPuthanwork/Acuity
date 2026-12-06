"""Capability: connection tracing in directed diagrams (flowcharts, pipelines, service maps, org charts).

Question: which box does the single arrow leaving box A point to? Knobs (one swept at a time):
  n_nodes       boxes on the canvas
  crossings     other arrows that cross the queried arrow
  curvature     arrows bend into arcs (fraction of their length), so they must be traced, not extrapolated
  arrowhead_px  arrowhead size shrinks, so direction gets harder to read
"""
from __future__ import annotations

import math
import random
import re
from typing import Any

from acuity.capabilities.base import Capability
from acuity.schema import KnobDef, TaskSpec

LABELS = ["Auth", "Queue", "Cache", "Billing", "Search", "Ledger", "Router", "Worker", "Mailer", "Gateway",
          "Index", "Vault", "Audit", "Metrics", "Store", "Notify", "Parser", "Upload", "Profile", "Export"]
BOX_W, BOX_H = 88, 34
COLS, ROWS = 5, 4
Q_RE = re.compile(r'arrow leaving the box "([^"]+)"')


def _bezier(p0, p1, p2, p3, n: int = 40) -> list[tuple[float, float]]:
    pts = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        pts.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return pts


def _seg_cross(a, b, c, d) -> bool:
    def o(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return (o(a, b, c) * o(a, b, d) < 0) and (o(c, d, a) * o(c, d, b) < 0)


def _poly_cross(p: list, q: list) -> bool:
    for i in range(len(p) - 1):
        for j in range(len(q) - 1):
            if _seg_cross(p[i], p[i + 1], q[j], q[j + 1]):
                return True
    return False


def _border_point(box: dict, toward: tuple[float, float]) -> tuple[float, float]:
    """Where the ray from the box centre towards `toward` leaves the box."""
    cx, cy = box["x"] + BOX_W / 2, box["y"] + BOX_H / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    s = min((BOX_W / 2) / abs(dx) if dx else 1e9, (BOX_H / 2) / abs(dy) if dy else 1e9)
    return cx + dx * s, cy + dy * s


def _inside(box: dict, x: float, y: float, pad: float = 0.0) -> bool:
    return box["x"] - pad <= x <= box["x"] + BOX_W + pad and box["y"] - pad <= y <= box["y"] + BOX_H + pad


def _clear(nodes: list, s: int, t: int, g: dict, pad: float = 2) -> bool:
    return not any(_inside(nodes[i], x, y, pad=pad) for i in range(len(nodes)) if i not in (s, t) for x, y in g["pts"])


def _edge_geom(src: dict, dst: dict, bend: float, sign: int) -> dict:
    sc = (src["x"] + BOX_W / 2, src["y"] + BOX_H / 2)
    dc = (dst["x"] + BOX_W / 2, dst["y"] + BOX_H / 2)
    L = math.hypot(dc[0] - sc[0], dc[1] - sc[1]) or 1
    nx, ny = -(dc[1] - sc[1]) / L * sign, (dc[0] - sc[0]) / L * sign
    c1 = (sc[0] + (dc[0] - sc[0]) / 3 + nx * bend * L, sc[1] + (dc[1] - sc[1]) / 3 + ny * bend * L)
    c2 = (sc[0] + 2 * (dc[0] - sc[0]) / 3 + nx * bend * L, sc[1] + 2 * (dc[1] - sc[1]) / 3 + ny * bend * L)
    p0 = _border_point(src, c1)
    p3 = _border_point(dst, c2)
    pts = _bezier(p0, c1, c2, p3)
    d = f"M {p0[0]:.2f} {p0[1]:.2f} C {c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {p3[0]:.2f} {p3[1]:.2f}"
    return {"d": d, "pts": [(round(x, 2), round(y, 2)) for x, y in pts]}


class Arrows(Capability):
    name = "arrows"
    title = "Connection tracing: directed diagrams"
    real_world = "Flowcharts, data pipelines, service maps, org charts"
    width = 760
    height = 560

    def knobs(self) -> dict[str, KnobDef]:
        return {
            "n_nodes": KnobDef("n_nodes", "boxes in the diagram", [5, 7, 10, 13, 16, 20], unit="boxes", base_level=2),
            "crossings": KnobDef("crossings", "other arrows crossing the traced arrow", [0, 1, 2, 3, 5, 7],
                                 unit="crossings", base_level=1),
            "curvature": KnobDef("curvature", "arrow bend as a fraction of its length", [0.0, 0.12, 0.25, 0.38, 0.5],
                                 unit="", base_level=0),
            "arrowhead_px": KnobDef("arrowhead_px", "arrowhead size", [14, 11, 9, 7, 6, 5], unit="px", base_level=1),
        }

    # ---------------- spec + answer ----------------
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        k = self.knobs()
        n = k["n_nodes"].value(levels["n_nodes"])
        want = min(k["crossings"].value(levels["crossings"]), n - 2)
        bend = k["curvature"].value(levels["curvature"])
        head = k["arrowhead_px"].value(levels["arrowhead_px"])
        cw, ch = (self.width - 40) / COLS, (self.height - 40) / ROWS
        slots = rng.sample(range(COLS * ROWS), n)
        labels = rng.sample(LABELS, n)
        nodes = []
        for s, lab in zip(slots, labels):
            r, c = divmod(s, COLS)
            nodes.append({"label": lab, "x": round(20 + c * cw + (cw - BOX_W) / 2 + rng.uniform(-14, 14), 1),
                          "y": round(20 + r * ch + (ch - BOX_H) / 2 + rng.uniform(-16, 16), 1)})

        def dist(i, j):
            return math.hypot(nodes[i]["x"] - nodes[j]["x"], nodes[i]["y"] - nodes[j]["y"])

        best = None
        for _attempt in range(60):
            a = rng.randrange(n)
            far = sorted((j for j in range(n) if j != a), key=lambda j: -dist(a, j))
            q = None
            for t in rng.sample(far[: max(1, len(far) // 2)], len(far[: max(1, len(far) // 2)])):
                g = _edge_geom(nodes[a], nodes[t], bend, rng.choice([-1, 1]))
                if _clear(nodes, a, t, g, pad=4):
                    q = g
                    break
            if q is None:  # no clear path from this box: try another source
                continue
            edges = [{"src": a, "dst": t, **q}]
            others = [i for i in range(n) if i != a]
            rng.shuffle(others)
            crossed = 0
            for s in others:  # every other box also has exactly one outgoing arrow
                pairs = {(e["src"], e["dst"]) for e in edges}
                # no reciprocal pairs: two arrows between the same boxes draw on top of each other
                cands = [j for j in range(n) if j != s and (j, s) not in pairs]
                rng.shuffle(cands)
                pick = None
                for j in cands:
                    g = _edge_geom(nodes[s], nodes[j], bend, rng.choice([-1, 1]))
                    if not _clear(nodes, s, j, g):
                        continue  # an arrow running under a third box reads as two arrows
                    x = _poly_cross(q["pts"], g["pts"])
                    if (crossed < want and x) or (crossed >= want and not x):
                        pick = (j, g, x)
                        break
                if pick is None:
                    j = cands[0] if cands else next(j for j in range(n) if j != s)
                    g = _edge_geom(nodes[s], nodes[j], bend, rng.choice([-1, 1]))
                    pick = (j, g, _poly_cross(q["pts"], g["pts"]))
                crossed += pick[2]
                edges.append({"src": s, "dst": pick[0], **pick[1]})
            score = abs(crossed - want)
            if best is None or score < best[0]:
                best = (score, a, edges, crossed)
            if score == 0:
                break
        if best is None:  # pathological layout: fall back to any edge; the legibility gate will reject it
            a, t = 0, 1
            q = _edge_geom(nodes[a], nodes[t], bend, 1)
            edges = [{"src": a, "dst": t, **q}] + [{"src": s, "dst": a, **_edge_geom(nodes[s], nodes[a], bend, 1)}
                                                  for s in range(1, n)]
            best = (0, a, edges, 0)
        _, a, edges, crossed = best
        rng.shuffle(edges)  # paint order must not reveal which arrow is queried
        options = sorted(nd["label"] for i, nd in enumerate(nodes) if i != a)
        data = {"nodes": nodes, "edges": edges, "query": a, "crossings": crossed, "bend": bend,
                "arrowhead": head, "options": options}
        spec = TaskSpec(
            capability=self.name, seed=seed, knobs=dict(levels), data=data,
            question=(f'In this diagram every box has exactly one outgoing arrow. Follow the arrow leaving the box '
                      f'"{nodes[a]["label"]}". Which box does it point to? Answer with the box name as a string. '
                      f"Options: {', '.join(options)}."),
            answer_type="choice", answer=None, theme=theme,
        )
        spec.answer = self.answer(spec)
        return spec

    def answer(self, spec: TaskSpec) -> str:
        d = spec.data
        e = next(e for e in d["edges"] if e["src"] == d["query"])
        return d["nodes"][e["dst"]]["label"]

    # ---------------- render ----------------
    def render_body(self, spec: TaskSpec) -> str:
        d = spec.data
        h = d["arrowhead"]
        out = [f'<svg width="{self.width}" height="{self.height}" xmlns="http://www.w3.org/2000/svg">',
               f'<defs><marker id="ah" data-ac="arrowhead" markerUnits="userSpaceOnUse" markerWidth="{h}" '
               f'markerHeight="{h}" viewBox="0 0 10 10" refX="10" refY="5" orient="auto">'
               f'<path d="M0,0 L10,5 L0,10 z" fill="var(--fg)"/></marker></defs>']
        for e in d["edges"]:
            out.append(f'<path data-ac="edge" d="{e["d"]}" fill="none" stroke="var(--fg)" stroke-width="1.6" '
                       f'marker-end="url(#ah)"/>')
        for nd in d["nodes"]:
            out.append(f'<rect data-ac="box" x="{nd["x"]}" y="{nd["y"]}" width="{BOX_W}" height="{BOX_H}" rx="6" '
                       f'fill="var(--panel)" stroke="var(--fg)" stroke-width="1.4"/>')
            out.append(f'<text data-ac="box-label" x="{nd["x"] + BOX_W / 2}" y="{nd["y"] + BOX_H / 2}" '
                       f'text-anchor="middle" dominant-baseline="central" font-size="13" '
                       f'fill="var(--fg)">{nd["label"]}</text>')
        out.append("</svg>")
        return "".join(out)

    # ---------------- independent solver ----------------
    def rederive(self, dom: dict[str, Any], question: str = "") -> str | None:
        m = Q_RE.search(question)
        if not m:
            return None
        src_label = m.group(1)
        els = [e for e in dom["elements"] if e["display"] != "none" and e["visibility"] != "hidden"]
        boxes = [e["bbox"] for e in els if e["kind"] == "box"]
        labels = [e for e in els if e["kind"] == "box-label"]

        def label_of(b):
            for lb in labels:
                cx, cy = lb["bbox"]["x"] + lb["bbox"]["w"] / 2, lb["bbox"]["y"] + lb["bbox"]["h"] / 2
                if b["x"] <= cx <= b["x"] + b["w"] and b["y"] <= cy <= b["y"] + b["h"]:
                    return lb["text"]
            return None

        def box_at(x, y):
            hits = [b for b in boxes if b["x"] - 3 <= x <= b["x"] + b["w"] + 3 and b["y"] - 3 <= y <= b["y"] + b["h"] + 3]
            return hits[0] if len(hits) == 1 else None

        leaving = []
        for e in els:
            if e["kind"] != "edge" or "marker-end" not in e["attrs"]:
                continue
            nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", e["attrs"].get("d", ""))]
            if len(nums) < 4:
                continue
            start, end = (nums[0], nums[1]), (nums[-2], nums[-1])  # the marker sits on the path's end
            sb = box_at(*start)
            if sb is not None and label_of(sb) == src_label:
                leaving.append(end)
        if len(leaving) != 1:
            return None
        tb = box_at(*leaving[0])
        return label_of(tb) if tb is not None else None

    def legibility(self, spec: TaskSpec, dom: dict[str, Any]) -> list[str]:
        from acuity.render import contrast

        issues = []
        d = spec.data
        if d["arrowhead"] < 5:
            issues.append(f"arrowhead {d['arrowhead']}px < 5px floor")
        for e in dom["elements"]:
            if e["kind"] == "box-label" and e["font_px"] < 10:
                issues.append(f"label font {e['font_px']}px < 10px")
                break
        edge = next((e for e in dom["elements"] if e["kind"] == "edge"), None)
        if edge and contrast(edge["stroke"], dom.get("body_bg", "")) < 3.0:
            issues.append("arrow contrast < 3")
        nodes = d["nodes"]
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                a, b = nodes[i], nodes[j]
                if abs(a["x"] - b["x"]) < BOX_W + 6 and abs(a["y"] - b["y"]) < BOX_H + 6:
                    issues.append("boxes overlap or touch")
                    break
        under = sum(1 for e in d["edges"] if not _clear(nodes, e["src"], e["dst"], e, pad=-2))
        if under:
            issues.append(f"{under} arrow(s) run underneath a third box")
        # the traced arrow must never run underneath another box (a person could not follow it)
        q = next(e for e in d["edges"] if e["src"] == d["query"])
        for i, nd in enumerate(nodes):
            if i in (q["src"], q["dst"]):
                continue
            if any(_inside(nd, x, y, pad=-2) for x, y in q["pts"]):
                issues.append(f"traced arrow passes under box {nd['label']}")
                break
        return issues

    def ambiguity(self, spec: TaskSpec, rederived: Any) -> str | None:
        d = spec.data
        q = next(e for e in d["edges"] if e["src"] == d["query"])
        ex, ey = q["pts"][-1]
        for i, nd in enumerate(d["nodes"]):
            if i == q["dst"]:
                continue
            dx = max(nd["x"] - ex, 0, ex - (nd["x"] + BOX_W))
            dy = max(nd["y"] - ey, 0, ey - (nd["y"] + BOX_H))
            if math.hypot(dx, dy) < 12:
                return f"arrow tip within 12px of box {nd['label']} as well as the target"
        return None
