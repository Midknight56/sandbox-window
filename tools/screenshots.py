"""Take one picture of every screen at 1920x1080 and at a phone size, from the running app with seeded data.

Usage: python tools/screenshots.py OUT_DIR [--showcase] [--sizes 1920x1080,phone-390x844]
The showcase switch leaves the label (fictional) off the customer names. Headless. No window. The app runs on the in memory stand in with the three fixtures, so the pictures do not
depend on the real Sandbox.
"""
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from pckit import clock, config, redact  # noqa: E402

from pckit.cassette import Cassette  # noqa: E402
from pckit.fake import FakeAgent, FakePartnerCentral  # noqa: E402
from sandbox_window import context, contract, events, seed, snapshot  # noqa: E402
from sandbox_window.web.app import create_app  # noqa: E402

ALL_SIZES = {"1920x1080": (1920, 1080), "1440x900": (1440, 900), "phone-390x844": (390, 844)}
SIZES = {"1920x1080": (1920, 1080), "phone-390x844": (390, 844)}


def build():
    settings = config.Settings(key_file=None, profile=None, data_dir=Path(tempfile.mkdtemp(prefix="sbw-shots-")),
                               source_product="Sandbox Window")
    fake = FakePartnerCentral(clock=clock.utcnow)
    fake.add_solution("S-1234567")
    fake.invitations.append({"Id": "engi-0123456789abc", "Status": "PENDING", "EngagementTitle": "Referral from AWS",
                             "PayloadType": "OpportunityInvitation", "ParticipantType": "RECEIVER"})
    fake.benefits.append({"Id": "b1", "Name": "Partner credits", "Status": "Active"})
    ctx = context.fake_context(settings, fake, agent=FakeAgent([FakeAgent.complete_result("Hello there")]), now=clock.utcnow)
    seed.seed(ctx, "week-of-pipeline")
    seed.seed(ctx, "revenue-month")
    events.collect(ctx, events.Poller(ctx, since="2000-01-01T00:00:00+00:00"))
    contract.run(ctx, only="hello")
    snapshot.save(ctx, "morning")
    sessions = settings.data_dir / "sessions"
    sessions.mkdir()
    cas = Cassette(sessions / "morning-run.jsonl", "record")
    ask = {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [
        {"type": "text", "text": "Please set the next steps of the Harbour Loom opportunity to: Call the buyer on Friday."}]}}}
    cas.record("mcp", "partnercentral-agents-mcp", "tools/call:sendMessage", ask, FakeAgent.approval_result("real", "t1"))
    ans = {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [
        {"type": "tool_approval_response", "toolUseId": "t1", "decision": "approve"}]}}}
    cas.record("mcp", "partnercentral-agents-mcp", "tools/call:sendMessage", ans,
               FakeAgent.complete_result("Next Steps has been updated to: Call the buyer on Friday."))
    return ctx


def check_masked(page, path: str) -> None:
    """Stop if the page shows an account number in any form (12 digits, or 4-4-4 with dashes or spaces)."""
    text = page.inner_text("body")
    if redact.mask_text(text) != text:
        raise SystemExit(f"An account number is shown unmasked on {path}. No picture was kept for it.")


def main(out_dir: str, showcase: bool = False, sizes: dict | None = None) -> int:
    from playwright.sync_api import sync_playwright
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ctx = build()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(ctx, port=port, showcase=showcase), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)
    base = f"http://127.0.0.1:{port}"
    oid = ctx.store.lookup("opportunity", "kestrel-logistics")["remote_id"]
    screens = {"board": "/", "opportunity": f"/o/{oid}", "invitations": "/invitations", "benefits": "/benefits",
               "revenue": "/revenue", "events": "/events", "sessions": "/sessions", "session": "/sessions/morning-run",
               "seed": "/seed", "contract": "/contract", "about": "/about", "missing-record": "/o/O999"}
    written = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for size_name, (w, h) in (sizes or SIZES).items():
            page = browser.new_context(viewport={"width": w, "height": h}).new_page()
            for name, path in screens.items():
                page.goto(base + path)
                page.wait_for_load_state("networkidle")
                check_masked(page, path)
                file = out / f"{name}-{size_name}.png"
                page.screenshot(path=str(file), full_page=True)
                written.append(file)
            # the confirm step and a seed preview
            page.goto(base + f"/o/{oid}")
            page.get_by_test_id("play-approve").click()
            file = out / f"confirm-step-{size_name}.png"
            page.screenshot(path=str(file))
            written.append(file)
            page.get_by_test_id("confirm-no").click()
            page.goto(base + "/seed")
            page.get_by_test_id("preview-launch-day").click()
            page.wait_for_load_state("networkidle")
            file = out / f"seed-preview-{size_name}.png"
            page.screenshot(path=str(file), full_page=True)
            written.append(file)
        browser.close()
    srv.should_exit = True
    for f in written:
        print(f)
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    chosen = None
    if "--sizes" in sys.argv:
        chosen = {n: ALL_SIZES[n] for n in sys.argv[sys.argv.index("--sizes") + 1].split(",")}
        args = [a for a in args if a != sys.argv[sys.argv.index("--sizes") + 1]]
    sys.exit(main(args[0] if args else "pictures", showcase="--showcase" in sys.argv, sizes=chosen))
