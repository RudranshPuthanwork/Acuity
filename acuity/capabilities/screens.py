"""Capabilities: screen grounding on a realistic SaaS admin screen (computer-use and browser agents).

An agent that reads the wrong table row, or clicks a button that is disabled, takes the wrong action. Both
capabilities render the same kind of page (sidebar, header with search, toolbar, orders table) as real HTML.

screen_table  "What is the Amount of order #48213?"   knobs: rows, id_similarity, row_guides
screen_state  "Which toolbar button is disabled?"     knobs: disabled_subtlety, n_buttons, style_mix
"""
from __future__ import annotations

import random
import re
from typing import Any

from acuity.capabilities.base import Capability
from acuity.render import THEMES, contrast, parse_rgb
from acuity.schema import KnobDef, TaskSpec

NAV = ["Dashboard", "Orders", "Customers", "Products", "Reports", "Settings"]
CUSTOMERS = ["Asha Rao", "Ben Ortiz", "Chen Wei", "Dana Kim", "Eli Novak", "Farah Ali", "Gita Shah", "Hugo Brun",
             "Ines Lopez", "Jon Park", "Kofi Mensah", "Lena Vogel", "Mira Das", "Nate Cole", "Omar Haddad",
             "Priya Nair", "Quinn Lee", "Rosa Diaz", "Sam Patel", "Tara Singh", "Uma Iyer", "Victor Hale",
             "Wen Zhou", "Yusuf Kaya", "Zoe Clark", "Arjun Mehta", "Bea Moreau", "Carl Jensen"]
STATUS = [("Paid", "#1a7f37"), ("Pending", "#9a6700"), ("Refunded", "#8250df"), ("Failed", "#cf222e")]
BUTTONS = ["Export", "Refund", "Archive", "Assign", "Duplicate", "Print", "Share", "Approve", "Merge", "Resend",
           "Tag"]
W, H = 920, 760
TABLE_SPACE = 560  # px available for header row + body rows


def _row_height(rows: int) -> int:
    return max(21, min(40, TABLE_SPACE // (rows + 1)))


def _money(v: float) -> str:
    return f"${v:,.2f}"


def _blend(fg: str, bg: str, alpha: float) -> str:
    f, b = parse_rgb(fg), parse_rgb(bg)
    return "#%02x%02x%02x" % tuple(round(alpha * x + (1 - alpha) * y) for x, y in zip(f, b))


def _page(spec: TaskSpec, rows: list[dict], buttons: list[dict], guides: int, rh: int, font_px: int = 13) -> str:
    """Shared admin-screen renderer. guides: 0 zebra + dividers, 1 dividers only, 2 neither."""
    nav = "".join(f'<div class="nav{" on" if n == "Orders" else ""}">{n}</div>' for n in NAV)
    btns = []
    for b in buttons:
        cls = {"primary": "btn primary", "outline": "btn", "ghost": "btn ghost"}[b["style"]]
        dis = ' disabled aria-disabled="true"' if b["disabled"] else ""
        op = f' style="opacity:{b["opacity"]}"' if b["disabled"] else ""
        btns.append(f'<button data-ac="button" class="{cls}"{dis}{op}>{b["label"]}</button>')
    body = []
    for i, r in enumerate(rows):
        st = dict(STATUS)[r["status"]]
        zebra = ' class="z"' if guides == 0 and i % 2 else ""
        body.append(
            f'<tr data-ac="row"{zebra}><td data-ac="cell">{r["id"]}</td><td data-ac="cell">{r["customer"]}</td>'
            f'<td data-ac="cell"><span class="pill" style="color:{st};border-color:{st}">{r["status"]}</span></td>'
            f'<td data-ac="cell" class="num">{_money(r["amount"])}</td><td data-ac="cell">{r["date"]}</td></tr>')
    divider = "1px solid var(--muted)" if guides <= 1 else "0"
    return f"""<style>
.app{{display:flex;height:{H}px;font-size:{font_px}px}}
.side{{width:150px;background:var(--panel);padding:16px 10px;box-sizing:border-box;border-right:1px solid var(--muted)}}
.brand{{font-weight:700;font-size:15px;margin:0 6px 18px}}
.nav{{padding:7px 8px;border-radius:6px;margin-bottom:2px}} .nav.on{{background:var(--bg);font-weight:600}}
.main{{flex:1;padding:14px 18px;box-sizing:border-box;overflow:hidden}}
.top{{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}}
h1{{font-size:20px;margin:0}} .search{{width:220px;padding:6px 10px;border:1px solid var(--muted);border-radius:6px;
color:var(--muted);background:var(--bg)}}
.bar{{display:flex;gap:8px;margin-bottom:12px;flex-wrap:nowrap}}
.btn{{font:inherit;padding:6px 10px;border-radius:6px;border:1px solid var(--fg);background:var(--panel);color:var(--fg)}}
.btn.primary{{background:var(--accent);border-color:var(--accent);color:var(--bg);font-weight:600}}
.btn.ghost{{border-color:transparent;background:transparent;text-decoration:underline}}
table{{border-collapse:collapse;width:100%}}
th{{text-align:left;font-weight:600;padding:0 10px;height:{rh}px;border-bottom:2px solid var(--fg)}}
td{{padding:0 10px;height:{rh}px;border-bottom:{divider};white-space:nowrap}}
tr.z td{{background:var(--panel)}} td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}}
.pill{{border:1px solid;border-radius:10px;padding:0 7px;font-size:{max(font_px - 2, 6)}px}}
</style><div class="app"><div class="side"><div class="brand">Northwind</div>{nav}</div>
<div class="main"><div class="top"><h1>Orders</h1><div class="search">Search orders…</div></div>
<div class="bar">{''.join(btns)}</div>
<table><thead><tr><th data-ac="col-header">Order</th><th data-ac="col-header">Customer</th>
<th data-ac="col-header">Status</th><th data-ac="col-header" class="num">Amount</th>
<th data-ac="col-header">Date</th></tr></thead><tbody>{''.join(body)}</tbody></table></div></div>"""


def _rows(rng: random.Random, n: int, similarity: int) -> tuple[list[dict], int]:
    """Order ids; the queried row's id gets look-alikes that share more and more digits with it."""
    target = rng.randrange(10000, 99999)
    ids = {target}
    t = str(target)
    while len(ids) < n:
        if similarity == 0:
            cand = rng.randrange(10000, 99999)
        elif similarity == 4 and str(t[:3] + t[4] + t[3]) not in map(str, ids) and t[3] != t[4]:
            cand = int(t[:3] + t[4] + t[3])  # transposed last two digits: #48213 vs #48231
        else:
            keep = min(similarity + 1, 4)
            cand = int(t[:keep] + "".join(str(rng.randrange(10)) for _ in range(5 - keep)))
        ids.add(cand)
    ids_l = sorted(ids, key=lambda _x: rng.random())
    rows = []
    for i in ids_l:
        rows.append({"id": f"#{i}", "customer": rng.choice(CUSTOMERS), "status": rng.choice(STATUS)[0],
                     "amount": round(rng.uniform(12, 9800), 2),
                     "date": f"2026-{rng.randrange(1, 12):02d}-{rng.randrange(1, 28):02d}"})
    return rows, ids_l.index(target)


def _buttons(rng: random.Random, n: int, opacity: float, style_mix: int) -> list[dict]:
    labels = rng.sample(BUTTONS, n)
    dis = rng.randrange(n)
    out = []
    for i, lab in enumerate(labels):
        style = "outline"
        if style_mix >= 1 and i == 0:
            style = "primary"
        if style_mix >= 2 and i != dis and rng.random() < 0.4:
            style = rng.choice(["primary", "ghost"])
        out.append({"label": lab, "disabled": i == dis, "opacity": opacity, "style": style})
    return out


def _center(e: dict) -> tuple[float, float]:
    b = e["bbox"]
    return b["x"] + b["w"] / 2, b["y"] + b["h"] / 2


def _read_buttons(dom: dict) -> list[dict]:
    return [e for e in dom["elements"] if e["kind"] == "button" and e["display"] != "none"]


class ScreenTable(Capability):
    name = "screen_table"
    title = "Screen grounding: reading a table row"
    real_world = "Computer-use and browser agents reading admin consoles, CRMs, order systems"
    width, height = W, H

    def knobs(self) -> dict[str, KnobDef]:
        return {
            "rows": KnobDef("rows", "rows in the table (row height shrinks to fit)", [6, 10, 14, 18, 22, 25],
                            unit="rows", base_level=1),
            "id_similarity": KnobDef("id_similarity", "order ids share leading digits with the asked one",
                                     [0, 1, 2, 3, 4], unit="", base_level=1),
            "row_guides": KnobDef("row_guides", "0 zebra + dividers, 1 dividers only, 2 no guides", [0, 1, 2],
                                  unit="", base_level=0),
        }

    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        k = self.knobs()
        n = k["rows"].value(levels["rows"])
        rows, ti = _rows(rng, n, k["id_similarity"].value(levels["id_similarity"]))
        data = {"rows": rows, "target": ti, "guides": k["row_guides"].value(levels["row_guides"]),
                "rh": _row_height(n), "font": 13, "buttons": _buttons(rng, 5, 0.4, 1)}
        spec = TaskSpec(self.name, seed, dict(levels), data,
                        f"On this admin screen, what is the Amount of order {rows[ti]['id']}? "
                        "Answer with the number only (no currency sign).",
                        "number", None, tolerance=0.004, theme=theme)
        spec.answer = self.answer(spec)
        return spec

    def answer(self, spec: TaskSpec) -> float:
        return spec.data["rows"][spec.data["target"]]["amount"]

    def render_body(self, spec: TaskSpec) -> str:
        d = spec.data
        return _page(spec, d["rows"], d["buttons"], d["guides"], d["rh"], d["font"])

    def rederive(self, dom: dict[str, Any], question: str = "") -> float | None:
        m = re.search(r"order (#\d+)", question)
        if not m:
            return None
        heads = {e["text"]: e["bbox"] for e in dom["elements"] if e["kind"] == "col-header"}
        if "Order" not in heads or "Amount" not in heads:
            return None
        cells = [e for e in dom["elements"] if e["kind"] == "cell"]

        def in_col(e, col):
            x, _ = _center(e)
            h = heads[col]
            return h["x"] - 2 <= x <= h["x"] + h["w"] + 2

        id_cells = [e for e in cells if in_col(e, "Order") and e["text"] == m.group(1)]
        if len(id_cells) != 1:
            return None
        _, y = _center(id_cells[0])
        amt = [e for e in cells if in_col(e, "Amount") and abs(_center(e)[1] - y) < 3]
        if len(amt) != 1:
            return None
        try:
            return float(amt[0]["text"].replace("$", "").replace(",", ""))
        except ValueError:
            return None

    def legibility(self, spec: TaskSpec, dom: dict[str, Any]) -> list[str]:
        issues = []
        cells = [e for e in dom["elements"] if e["kind"] == "cell"]
        if cells and min(e["font_px"] for e in cells) < 11:
            issues.append(f"cell font {min(e['font_px'] for e in cells)}px < 11px floor")
        rows = [e for e in dom["elements"] if e["kind"] == "row"]
        if rows and min(e["bbox"]["h"] for e in rows) < 20:
            issues.append("row height < 20px floor")
        if rows and max(e["bbox"]["y"] + e["bbox"]["h"] for e in rows) > self.height - 4:
            issues.append("table runs off the screen")
        if cells and contrast(cells[0]["color"], dom.get("body_bg", "")) < 4.5:
            issues.append("text contrast < 4.5")
        return issues

    def ambiguity(self, spec: TaskSpec, rederived: Any) -> str | None:
        ids = [r["id"] for r in spec.data["rows"]]
        if ids.count(ids[spec.data["target"]]) != 1:
            return "asked order id appears more than once"
        return None


class ScreenState(Capability):
    name = "screen_state"
    title = "Screen grounding: spotting the disabled control"
    real_world = "Agents deciding what they can click: disabled vs enabled buttons in real apps"
    width, height = W, H

    def knobs(self) -> dict[str, KnobDef]:
        return {
            "disabled_subtlety": KnobDef("disabled_subtlety", "opacity of the disabled button (1 = looks enabled)",
                                         [0.35, 0.5, 0.62, 0.72, 0.8, 0.86], unit="opacity", base_level=1),
            "n_buttons": KnobDef("n_buttons", "buttons in the toolbar", [3, 5, 7, 8, 10], unit="buttons",
                                 base_level=1),
            "style_mix": KnobDef("style_mix", "0 uniform buttons, 1 one primary, 2 mixed primary/ghost styles",
                                 [0, 1, 2], unit="", base_level=0),
        }

    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        k = self.knobs()
        btns = _buttons(rng, k["n_buttons"].value(levels["n_buttons"]),
                        k["disabled_subtlety"].value(levels["disabled_subtlety"]),
                        k["style_mix"].value(levels["style_mix"]))
        rows, _ = _rows(rng, 10, 0)
        options = sorted(b["label"] for b in btns)
        data = {"rows": rows, "buttons": btns, "options": options, "rh": _row_height(10)}
        spec = TaskSpec(self.name, seed, dict(levels), data,
                        "Exactly one button in the toolbar above the table is disabled (greyed out, cannot be "
                        f"clicked). Which one? Answer with its label as a string. Options: {', '.join(options)}.",
                        "choice", None, theme=theme)
        spec.answer = self.answer(spec)
        return spec

    def answer(self, spec: TaskSpec) -> str:
        return next(b["label"] for b in spec.data["buttons"] if b["disabled"])

    def render_body(self, spec: TaskSpec) -> str:
        d = spec.data
        return _page(spec, d["rows"], d["buttons"], 0, d["rh"])

    def rederive(self, dom: dict[str, Any], question: str = "") -> str | None:
        btns = _read_buttons(dom)
        dis = [b for b in btns if "disabled" in b["attrs"] or b["attrs"].get("aria-disabled") == "true"]
        # the DOM state and what is drawn must agree: disabled ones faded, enabled ones fully opaque
        if any(b["opacity"] >= 0.95 for b in dis) or any(b["opacity"] < 0.999 for b in btns if b not in dis):
            return None
        return dis[0]["text"] if len(dis) == 1 else None

    def legibility(self, spec: TaskSpec, dom: dict[str, Any]) -> list[str]:
        issues = []
        t = THEMES[spec.theme]
        for b in spec.data["buttons"]:
            if b["disabled"]:
                faded = _blend(t["fg"], t["panel"], b["opacity"])
                c = contrast(faded, t["fg"])
                if c < 1.25:
                    issues.append(f"disabled button differs from enabled text by contrast {c:.2f} < 1.25")
        btns = _read_buttons(dom)
        if btns and max(b["bbox"]["x"] + b["bbox"]["w"] for b in btns) > self.width - 4:
            issues.append("toolbar overflows the screen")
        if btns and min(b["font_px"] for b in btns) < 11:
            issues.append("button font < 11px")
        return issues
