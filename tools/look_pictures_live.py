"""One picture of the board from the REAL Sandbox, at 1440 wide and at a phone width. Reads only.

Usage (key file in place): python tools/look_pictures_live.py OUT_DIR [--showcase]
The page is loaded once. The phone picture is the same loaded page at a narrow width, so nothing is read twice.
Every call to the service is counted by name and printed. Nothing is written to the Sandbox.
"""
import collections
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pckit import redact  # noqa: E402
from pckit.config import load_settings  # noqa: E402
from sandbox_window.context import real_context  # noqa: E402
from sandbox_window.web.app import create_app  # noqa: E402


def main(out_dir: str, showcase: bool) -> int:
    from playwright.sync_api import sync_playwright
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ctx = real_context(load_settings("Sandbox Window"))
    calls = collections.Counter()
    ctx.selling.meta.events.register("before-call.*.*", lambda model, **kw: calls.update([model.name]))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(ctx, port=port, showcase=showcase), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)
    written = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        page.goto(f"http://127.0.0.1:{port}/")
        page.wait_for_load_state("networkidle")
        text = page.inner_text("body")
        if redact.mask_text(text) != text:
            raise SystemExit("An account number is shown unmasked. No picture was kept.")
        for name, size in (("board-live-1440", (1440, 900)), ("board-live-phone", (390, 844))):
            page.set_viewport_size({"width": size[0], "height": size[1]})
            page.wait_for_timeout(300)
            file = out / f"{name}.png"
            page.screenshot(path=str(file), full_page=True)
            written.append(file)
        browser.close()
    srv.should_exit = True
    print("calls to the Sandbox:", dict(calls), "total", sum(calls.values()))
    for f in written:
        print(f)
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(main(args[0] if args else "pictures", "--showcase" in sys.argv))
