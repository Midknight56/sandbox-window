"""The cover picture, 1500 x 1000 (3 to 2): a headless render of a cover page in the app's own theme.

Usage: python tools/make_cover.py [OUT.png]
Uses the app's css (colours, font, glass pane values) and the board picture in docs/pictures. No other art.
"""
import base64
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "sandbox_window" / "web" / "static"

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<style>
@font-face { font-family: "Nunito"; font-weight: 200 1000; src: url("%(font)s") format("woff2"); }
%(css_vars)s
html, body { margin: 0; width: 1500px; height: 1000px; overflow: hidden; font-family: "Nunito", sans-serif; }
.cover { position: relative; width: 1500px; height: 1000px; background: linear-gradient(160deg, var(--teal-deep), var(--teal-deeper)); color: var(--on-teal); }
.left { position: absolute; left: 64px; top: 110px; width: 520px; }
.mark { width: 120px; height: 120px; margin-bottom: 28px; }
.mark .m1 { fill: var(--mint); } .mark .m2 { fill: var(--teal); } .mark .m3 { fill: var(--teal-ink); }
h1 { margin: 0; font-size: 112px; line-height: .98; font-weight: 900; letter-spacing: -2px; }
p { margin: 36px 0 0; font-size: 56px; line-height: 1.08; font-weight: 800; color: var(--mint); }
.screen { position: absolute; left: 724px; top: 150px; width: 1120px; border-radius: 22px; box-shadow: 0 30px 80px rgba(0,0,0,.45); border: 4px solid var(--glass-edge); }
.pane { position: absolute; left: 622px; top: 0; width: 72px; height: 1000px;
  background-image: repeating-linear-gradient(90deg, transparent 0, var(--glass-flute-hi) 6px, transparent 13px, var(--glass-flute-lo) 18px, transparent 24px),
                    linear-gradient(180deg, var(--glass-fill-top), var(--glass-fill-bottom));
  backdrop-filter: blur(var(--glass-blur)); border-left: 3px solid var(--glass-edge); border-right: 3px solid var(--glass-edge); box-shadow: var(--shadow-pane); }
</style></head><body><div class="cover">
<img class="screen" src="%(shot)s" alt="">
<div class="pane"></div>
<div class="left">
<svg class="mark" viewBox="0 0 32 32" aria-hidden="true"><path class="m3" d="M16 15 28 21 16 27 4 21z"/><path class="m2" d="M16 9.5 28 15.5 16 21.5 4 15.5z"/><path class="m1" d="M16 4 28 10 16 16 4 10z"/></svg>
<h1>Sandbox Window</h1>
<p>See and play your Sandbox catalog</p>
</div></div></body></html>"""


def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def main(out: Path) -> int:
    from playwright.sync_api import sync_playwright
    css = (WEB / "app.css").read_text(encoding="utf-8")
    root_block = css[css.index(":root {"):css.index("}", css.index(":root {")) + 1]
    html = PAGE % {"font": data_uri(WEB / "fonts" / "nunito-latin-wght-normal.woff2", "font/woff2"), "css_vars": root_block,
                   "shot": data_uri(ROOT / "docs" / "pictures" / "board.png", "image/png")}
    page_file = Path(tempfile.mkdtemp(prefix="cover-")) / "cover.html"
    page_file.write_text(html, encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        page.goto(page_file.as_uri())
        page.wait_for_load_state("load")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(out), clip={"x": 0, "y": 0, "width": 1500, "height": 1000})
        browser.close()
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "pictures" / "cover.png"))
