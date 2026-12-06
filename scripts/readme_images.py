"""Screenshot the report into docs/img/ for the README.  Usage: python scripts/readme_images.py results/real"""
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

out = Path(sys.argv[1] if len(sys.argv) > 1 else "results/mock-demo")
page = (out / "report" / "index.html").resolve()
img = Path("docs/img")
img.mkdir(parents=True, exist_ok=True)
exe = os.environ.get("ACUITY_CHROMIUM") or ("/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists()
                                            else None)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2, color_scheme="light")
    pg.goto(page.as_uri())
    for y in range(0, 20000, 700):  # load the lazy images
        pg.evaluate(f"window.scrollTo(0,{y})")
        pg.wait_for_timeout(40)
    pg.add_style_tag(content="nav{position:static!important}")  # keep the sticky bar out of element shots
    pg.evaluate("window.scrollTo(0,0)")
    pg.wait_for_timeout(600)
    pg.locator("header.hero").screenshot(path=str(img / "report-hero.png"))
    pg.locator("#rx .capblock").first.screenshot(path=str(img / "prescription-gauge.png"))
    pg.locator("#ladders").screenshot(path=str(img / "ladders.png"))
    b.close()
lad = Image.open(img / "ladders.png").convert("RGB")
lad.save(img / "ladders.jpg", quality=86, optimize=True)
(img / "ladders.png").unlink()
print("wrote", *sorted(p.name for p in img.iterdir()))
