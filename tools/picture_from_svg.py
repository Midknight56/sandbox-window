"""Write a drawing's picture and its one page PDF from its SVG source (docs/diagrams/NAME.svg, one sheet of 1500 x 1000).

Usage: python tools/picture_from_svg.py NAME        (NAME is architecture or flow)
The picture is 3000 x 2000 (the sheet at 2 times). Headless browser, no window. The SVG holds its own font, so nothing is read from the network.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def picture_from_svg(svg: Path, png: Path, pdf: Path) -> None:
    from playwright.sync_api import sync_playwright
    page_html = ("<!doctype html><style>@page { size: 1500px 1000px; margin: 0 } body { margin: 0 } svg { display: block }</style>"
                 + svg.read_text(encoding="utf-8"))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        page.set_content(page_html)
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(300)
        page.screenshot(path=str(png))
        page.pdf(path=str(pdf), width="1500px", height="1000px", print_background=True, page_ranges="1")
        browser.close()


if __name__ == "__main__":
    name = sys.argv[1]
    picture_from_svg(ROOT / "docs" / "diagrams" / f"{name}.svg", ROOT / "docs" / "pictures" / f"{name}.png", ROOT / "docs" / "pictures" / f"{name}.pdf")
    print("wrote", name)
