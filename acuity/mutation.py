"""Mutation testing of the generators: inject realistic bugs and prove the gates catch each one.

Each mutant wraps a real capability and breaks exactly one thing. For every mutant we build N candidate tasks
and record which gates fired. A mutant is "caught" when at least 75% of its candidates are rejected, and the
gate that was designed to catch it is among those that fired. The un-mutated control must mostly pass, which
shows the gates are discriminating and not simply rejecting everything.
"""
from __future__ import annotations

import json
import random
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from acuity import capabilities, models
from acuity.capabilities.arrows import Arrows
from acuity.capabilities.base import Capability
from acuity.capabilities.counting import Counting
from acuity.capabilities.gauge import Gauge
from acuity.capabilities.screens import ScreenState, ScreenTable
from acuity.factory import Factory, derive_seed
from acuity.render import Renderer
from acuity.schema import TaskSpec


@dataclass
class Mutant:
    name: str
    capability: str
    bug: str
    expected_gate: str
    make: Callable[[], Capability]


# ---------------- gauge mutants ----------------
class G_AnswerOffByOne(Gauge):
    def answer(self, spec: TaskSpec) -> float:
        d = spec.data
        return round(super().answer(spec) + (d["vmax"] - d["vmin"]) / d["divisions"], 6)


class G_NeedleWrongTick(Gauge):
    def render_body(self, spec: TaskSpec) -> str:
        bumped = TaskSpec(**{**spec.__dict__, "data": {**spec.data, "tick_index": spec.data["tick_index"] + 1}})
        return super().render_body(bumped)


class G_LabelsShifted(Gauge):
    def render_body(self, spec: TaskSpec) -> str:
        body = super().render_body(spec)
        step = (spec.data["vmax"] - spec.data["vmin"]) / 10
        return re.sub(r'(data-ac="label"[^>]*>)([-\d.]+)(<)',
                      lambda m: f"{m.group(1)}{float(m.group(2)) + step:g}{m.group(3)}", body)


class G_TicksTooDense(Gauge):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        spec.data["divisions"] = 600
        spec.data["tick_index"] = spec.data["tick_index"] * 6
        spec.answer = self.answer(spec)
        return spec


class G_NeedleBetweenTicks(Gauge):
    def render_body(self, spec: TaskSpec) -> str:
        half = TaskSpec(**{**spec.__dict__, "data": {**spec.data, "tick_index": spec.data["tick_index"] + 0.5}})
        return super().render_body(half)

    def rederive(self, dom: dict[str, Any], question: str = "") -> float | None:
        return super().rederive(dom, question)


class G_AnswerLeakedInQuestion(Gauge):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        spec.question += f" (debug: expected {spec.answer:g})"
        return spec


class G_SeedIgnored(Gauge):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        return super().make_spec(random.Random(0), levels, 0, "light")


class G_ThemeLeaksIntoLayout(Gauge):
    def render_body(self, spec: TaskSpec) -> str:
        if spec.theme in ("dark", "blueprint", "industrial"):
            spec = TaskSpec(**{**spec.__dict__, "data": {**spec.data, "tick_index": spec.data["tick_index"] + 1}})
        return super().render_body(spec)


# ---------------- counting mutants ----------------
class C_CountOffByOne(Counting):
    def answer(self, spec: TaskSpec) -> int:
        return super().answer(spec) + 1


class C_HiddenTargetCounted(Counting):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        tgt = next(it for it in spec.data["items"] if it["kind"] == "target")
        tgt["hidden"] = True  # rendered invisible ...
        spec.answer = sum(1 for it in spec.data["items"] if it["kind"] == "target")  # ... but still counted
        return spec


class C_LookalikeSameColour(Counting):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        tgt_fill = next(it["fill"] for it in spec.data["items"] if it["kind"] == "target")
        for it in spec.data["items"]:
            if it["kind"] == "hue":
                it["fill"] = tgt_fill  # colour bug: look-alikes drawn in the target colour
        spec.data["delta"] = 0
        spec.answer = sum(1 for it in spec.data["items"] if it["kind"] == "target")
        return spec


class C_TargetFullyOccluded(Counting):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        items = spec.data["items"]
        tgt = next(it for it in items if it["kind"] == "target")
        items.append({**tgt, "kind": "noleaf", "leaf": False, "r": tgt["r"] * 1.4,
                      "fill": "#777777", "z": 2.0})  # a grey box-like fruit painted on top
        return spec


# ---------------- arrows mutants ----------------
class A_DirectionReversed(Arrows):
    def render_body(self, spec: TaskSpec) -> str:
        body = super().render_body(spec)

        def flip(m: re.Match) -> str:
            n = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", m.group(1))]
            p0, c1, c2, p3 = n[0:2], n[2:4], n[4:6], n[6:8]
            return (f'd="M {p3[0]:.2f} {p3[1]:.2f} C {c2[0]:.2f} {c2[1]:.2f} {c1[0]:.2f} {c1[1]:.2f} '
                    f'{p0[0]:.2f} {p0[1]:.2f}"')

        return re.sub(r'd="(M [^"]+)"(?= fill="none")', flip, body)


class A_AnswerIsSource(Arrows):
    def answer(self, spec: TaskSpec) -> str:
        return spec.data["nodes"][spec.data["query"]]["label"]


class A_TinyArrowheads(Arrows):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        spec.data["arrowhead"] = 2
        return spec


# ---------------- screen mutants ----------------
class T_NeighbourRowAmount(ScreenTable):
    def answer(self, spec: TaskSpec) -> float:
        rows, t = spec.data["rows"], spec.data["target"]
        return rows[(t + 1) % len(rows)]["amount"]


class T_TinyFont(ScreenTable):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        spec.data["font"] = 7
        return spec


class S_DisabledDrawnEnabled(ScreenState):
    def make_spec(self, rng: random.Random, levels: dict[str, int], seed: int, theme: str) -> TaskSpec:
        spec = super().make_spec(rng, levels, seed, theme)
        for b in spec.data["buttons"]:
            b["opacity"] = 1.0  # state flag set, but nothing on screen shows it
        return spec


class S_WrongButtonAnswer(ScreenState):
    def answer(self, spec: TaskSpec) -> str:
        return next(b["label"] for b in spec.data["buttons"] if not b["disabled"])


MUTANTS: list[Mutant] = [
    Mutant("gauge_answer_off_by_one_tick", "gauge", "answer() adds one minor step", "rederive", G_AnswerOffByOne),
    Mutant("gauge_needle_drawn_at_wrong_tick", "gauge", "renderer draws the needle one tick late", "rederive",
           G_NeedleWrongTick),
    Mutant("gauge_labels_shifted", "gauge", "scale labels shifted by one major step", "rederive",
           G_LabelsShifted),
    Mutant("gauge_ticks_too_dense", "gauge", "600 divisions: ticks under the 3 px floor", "legibility",
           G_TicksTooDense),
    Mutant("gauge_needle_between_ticks", "gauge", "needle drawn half-way between two ticks", "unambiguous",
           G_NeedleBetweenTicks),
    Mutant("gauge_answer_leaked_in_question", "gauge", "question text contains the answer", "needs_image",
           G_AnswerLeakedInQuestion),
    Mutant("gauge_theme_leaks_into_layout", "gauge", "dark themes draw the needle one tick off",
           "look_invariant", G_ThemeLeaksIntoLayout),
    Mutant("gauge_seed_ignored", "gauge", "generator ignores the seed: every task identical", "not_duplicate",
           G_SeedIgnored),
    Mutant("counting_answer_off_by_one", "counting", "answer() returns count + 1", "rederive", C_CountOffByOne),
    Mutant("counting_hidden_target_counted", "counting", "an invisible target is still counted", "rederive",
           C_HiddenTargetCounted),
    Mutant("counting_lookalike_same_colour", "counting", "look-alikes painted in the target colour",
           "legibility", C_LookalikeSameColour),
    Mutant("arrows_direction_reversed", "arrows", "renderer draws every arrow backwards", "rederive",
           A_DirectionReversed),
    Mutant("arrows_answer_is_source_box", "arrows", "answer() names the source box, not the target", "rederive",
           A_AnswerIsSource),
    Mutant("arrows_tiny_arrowheads", "arrows", "arrowheads drawn at 2 px", "legibility", A_TinyArrowheads),
    Mutant("screen_table_neighbour_row", "screen_table", "answer() reads the amount from the next row",
           "rederive", T_NeighbourRowAmount),
    Mutant("screen_table_tiny_font", "screen_table", "table text rendered at 7 px", "legibility", T_TinyFont),
    Mutant("screen_state_disabled_looks_enabled", "screen_state", "disabled button drawn fully opaque",
           "rederive", S_DisabledDrawnEnabled),
    Mutant("screen_state_wrong_button", "screen_state", "answer() names an enabled button", "rederive",
           S_WrongButtonAnswer),
    Mutant("counting_target_fully_occluded", "counting", "a target is covered by another item", "legibility",
           C_TargetFullyOccluded),
]


def run_mutation(out: Path, n: int = 6, seed: int = 2026, log=print) -> dict[str, Any]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    blind = models.get("mock-small")
    rows = []
    with Renderer() as R:
        controls = {}
        for cname in sorted({m.capability for m in MUTANTS}):
            fac = Factory(R, out / "mut_tmp", blind)
            cap = capabilities.get(cname)
            acc = sum(fac.build(cap, cap.full_levels(), derive_seed(seed, "control", cname, i)).accepted
                      for i in range(n))
            controls[cname] = acc / n
            log(f"  control {cname}: {acc}/{n} accepted")
        for m in MUTANTS:
            fac = Factory(R, out / "mut_tmp", blind)
            cap = m.make()
            fired: Counter = Counter()
            rejected = 0
            for i in range(n):
                s = derive_seed(seed, "control", m.capability, i)  # same seeds as the control
                t = fac.build(cap, cap.full_levels(), s)
                rejected += not t.accepted
                fired.update(g.gate for g in t.gates if not g.passed)
            caught = rejected / n >= 0.75 and fired.get(m.expected_gate, 0) > 0
            rows.append({"mutant": m.name, "capability": m.capability, "bug": m.bug,
                         "expected_gate": m.expected_gate, "rejected": rejected, "n": n,
                         "gates_fired": dict(fired), "caught": caught})
            log(f"  {'CAUGHT' if caught else 'MISSED'} {m.name:36s} rejected {rejected}/{n} by {dict(fired)}")
    import shutil
    shutil.rmtree(out / "mut_tmp", ignore_errors=True)
    report = {"controls_accept_rate": controls, "mutants": rows,
              "caught": sum(r["caught"] for r in rows), "total": len(rows)}
    (out / "mutation_report.json").write_text(json.dumps(report, indent=1, sort_keys=True))
    md = ["# Mutation report", "",
          f"**{report['caught']} of {report['total']} injected bugs caught.** "
          f"Un-mutated control acceptance: " + ", ".join(f"{k} {v:.0%}" for k, v in controls.items()), "",
          "| Mutant | Injected bug | Designed to be caught by | Rejected | Gates that fired | Caught |",
          "|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| `{r['mutant']}` | {r['bug']} | {r['expected_gate']} | {r['rejected']}/{r['n']} | "
                  f"{', '.join(f'{k}×{v}' for k, v in r['gates_fired'].items())} | {'yes' if r['caught'] else 'NO'} |")
    (out / "mutation_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return report
