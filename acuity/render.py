"""HTML/SVG -> PNG via headless Chromium, plus a DOM read-back used by the independent solver and gates.

Elements that matter to a question carry a `data-ac="<kind>"` attribute (tick, label, needle, item, ...).
The kind says WHAT an element is (as a person would see it), never what the answer is. Solvers must
compute answers from geometry, colour and text read back from the browser.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Any

THEMES: dict[str, dict[str, str]] = {
    "light": {"bg": "#ffffff", "fg": "#1f2328", "muted": "#8c959f", "panel": "#f6f8fa", "accent": "#0969da",
              "font": "'DejaVu Sans', 'Liberation Sans', sans-serif"},
    "dark": {"bg": "#0d1117", "fg": "#e6edf3", "muted": "#7d8590", "panel": "#161b22", "accent": "#2f81f7",
             "font": "'DejaVu Sans', 'Liberation Sans', sans-serif"},
    "blueprint": {"bg": "#0b3d91", "fg": "#f0f6ff", "muted": "#9ec1ff", "panel": "#0e4aa8", "accent": "#ffd33d",
                  "font": "'DejaVu Sans Mono', monospace"},
    "sepia": {"bg": "#f4ecd8", "fg": "#3b2f1e", "muted": "#9a8467", "panel": "#ebe0c5", "accent": "#a0522d",
              "font": "'DejaVu Serif', 'Liberation Serif', serif"},
    "industrial": {"bg": "#2b2b2b", "fg": "#f2f2f2", "muted": "#a0a0a0", "panel": "#3a3a3a", "accent": "#ff9f1c",
                   "font": "'Liberation Sans', 'DejaVu Sans', sans-serif"},
}

_DOM_JS = r"""
() => {
  const out = [];
  const els = document.querySelectorAll('[data-ac]');
  for (const el of els) {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const attrs = {};
    for (const a of el.attributes) attrs[a.name] = a.value;
    let visible_frac = null;
    if (el.dataset.acSample === '1' && r.width > 0 && r.height > 0) {
      // sample a grid inside the bbox and ask the browser what is on top
      // of the sample points that fall inside the shape, how many show it on top?
      let hit = 0, tot = 0;
      for (let i = 1; i < 10; i++) for (let j = 1; j < 10; j++) {
        const x = r.left + r.width * i / 10, y = r.top + r.height * j / 10;
        const stack = document.elementsFromPoint(x, y);
        if (!stack.includes(el)) continue;  // point outside the shape itself
        tot++;
        const top = stack[0];
        if (top === el || el.contains(top)) hit++;
      }
      visible_frac = tot ? hit / tot : 0;
    }
    out.push({
      kind: el.dataset.ac, tag: el.tagName.toLowerCase(), attrs,
      bbox: {x: r.left, y: r.top, w: r.width, h: r.height},
      fill: cs.fill, stroke: cs.stroke, color: cs.color, opacity: parseFloat(cs.opacity),
      display: cs.display, visibility: cs.visibility,
      font_px: parseFloat(cs.fontSize), text: (el.textContent || '').trim(),
      visible_frac,
    });
  }
  const bodyBg = getComputedStyle(document.body).backgroundColor;
  return {elements: out, body_bg: bodyBg};
}
"""


@dataclass
class Rendered:
    png: bytes
    dom: dict[str, Any]

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.png).hexdigest()


def page_html(body: str, theme: str, width: int, height: int) -> str:
    t = THEMES[theme]
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
:root {{ --bg:{t['bg']}; --fg:{t['fg']}; --muted:{t['muted']}; --panel:{t['panel']}; --accent:{t['accent']}; }}
* {{ animation: none !important; transition: none !important; }}
html,body {{ margin:0; padding:0; background:var(--bg); color:var(--fg); font-family:{t['font']}; }}
#stage {{ width:{width}px; height:{height}px; position:relative; overflow:hidden; }}
</style></head><body><div id="stage">{body}</div></body></html>"""


class Renderer:
    """Keeps one Chromium open. Use as a context manager; nested use shares the same browser
    (Playwright's sync API cannot start twice in one thread)."""

    _shared: dict[str, Any] = {"pw": None, "browser": None, "refs": 0}

    def __enter__(self) -> "Renderer":
        sh = Renderer._shared
        if sh["refs"] == 0:
            from playwright.sync_api import sync_playwright

            sh["pw"] = sync_playwright().start()
            exe = os.environ.get("ACUITY_CHROMIUM") or None
            if exe is None and os.path.exists("/opt/pw-browsers/chromium"):
                exe = "/opt/pw-browsers/chromium"
            sh["browser"] = sh["pw"].chromium.launch(
                executable_path=exe, args=["--font-render-hinting=none", "--disable-lcd-text"]
            )
        sh["refs"] += 1
        self._browser = sh["browser"]
        return self

    def __exit__(self, *exc: Any) -> None:
        sh = Renderer._shared
        sh["refs"] -= 1
        if sh["refs"] == 0:
            sh["browser"].close()
            sh["pw"].stop()
            sh["pw"] = sh["browser"] = None

    def render(self, body: str, theme: str, width: int, height: int) -> Rendered:
        page = self._browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        try:
            page.set_content(page_html(body, theme, width, height), wait_until="load")
            png = page.locator("#stage").screenshot(animations="disabled")
            dom = page.evaluate(_DOM_JS)
        finally:
            page.close()
        return Rendered(png=png, dom=dom)


# ---------- colour helpers used by legibility gates ----------
_RGB = re.compile(r"rgba?\(([^)]+)\)")


def parse_rgb(css: str) -> tuple[float, float, float] | None:
    if not css:
        return None
    if css.startswith("#") and len(css) == 7:
        return tuple(int(css[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
    m = _RGB.match(css.strip())
    if not m:
        return None
    parts = [p.strip() for p in m.group(1).replace("/", ",").split(",")]
    return float(parts[0]), float(parts[1]), float(parts[2])


def rel_luminance(rgb: tuple[float, float, float]) -> float:
    def ch(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    ra, rb = parse_rgb(a), parse_rgb(b)
    if ra is None or rb is None:
        return 21.0
    la, lb = rel_luminance(ra), rel_luminance(rb)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def rgb_distance(a: str, b: str) -> float:
    ra, rb = parse_rgb(a), parse_rgb(b)
    if ra is None or rb is None:
        return 999.0
    return sum((x - y) ** 2 for x, y in zip(ra, rb)) ** 0.5
