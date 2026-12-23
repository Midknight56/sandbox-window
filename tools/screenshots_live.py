"""Take pictures of the screens with the REAL Sandbox behind them (after a real seed).

Usage (from the repo folder, key file in place): python tools/screenshots_live.py OUT_DIR
It reads the real Sandbox and the local data folder `.pckit` (events, recorded sessions, contract results, snapshots).
Nothing is written to the Sandbox: the seed page picture is a preview (dry run).
Headless. No window.
"""
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pckit import redact  # noqa: E402
from pckit import redact  # noqa: E402
from pckit.config import load_settings  # noqa: E402
from sandbox_window.context import real_context  # noqa: E402
from sandbox_window.web.app import create_app  # noqa: E402

SIZES = {"1920x1080": (1920, 1080), "phone-390x844": (390, 844)}


def check_masked(page, path: str) -> None:
    """Stop if the page shows an account number in any form (12 digits, or 4-4-4 with dashes or spaces)."""
    text = page.inner_text("body")
    if redact.mask_text(text) != text:
        raise SystemExit(f"An account number is shown unmasked on {path}. No picture was kept for it.")


def main(out_dir: str) -> int:
    from playwright.sync_api import sync_playwright
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ctx = real_context(load_settings("Sandbox Window"))
    stored = ctx.store.lookup("opportunity", "brightwater-coop")
    if not stored:
        print("Seed first: sbw seed week-of-pipeline")
        return 1
    sessions = sorted(p.stem for p in ctx.sessions_dir.glob("*.jsonl")) if ctx.sessions_dir.exists() else []
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(ctx, port=port), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)
    base = f"http://127.0.0.1:{port}"
    screens = {"board": "/", "opportunity": f"/o/{stored['remote_id']}", "events": "/events", "sessions": "/sessions",
               "contract": "/contract", "seed": "/seed", "about": "/about"}
    if sessions:
        screens["session"] = f"/sessions/{sessions[0]}"
    written = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for size_name, (w, h) in SIZES.items():
            page = browser.new_context(viewport={"width": w, "height": h}).new_page()
            problems = []
            page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
            for name, path in screens.items():
                page.goto(base + path)
                page.wait_for_load_state("networkidle")
                check_masked(page, path)
                file = out / f"{name}-live-{size_name}.png"
                page.screenshot(path=str(file), full_page=True)
                written.append(file)
            page.goto(base + "/seed")
            page.get_by_test_id("preview-launch-day").click()
            page.wait_for_load_state("networkidle")
            file = out / f"seed-preview-live-{size_name}.png"
            page.screenshot(path=str(file), full_page=True)
            written.append(file)
            if problems:
                print("console errors:", problems)
        browser.close()
    srv.should_exit = True
    for f in written:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "pictures"))
