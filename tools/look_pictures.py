"""Pictures of every screen and state at 1440 wide and at a phone width, from the running app with seeded data.

Usage: python tools/look_pictures.py OUT_DIR [--showcase]

Headless, no window. The app runs on the in memory stand in. It works on older versions of the app too (it only uses
`create_app`, and asks for the showcase switch only when the app has one), so a before set and an after set can be
taken with the same file. The showcase switch leaves the label (fictional) off the customer names.
A picture is refused if a page shows an account number in any form.
"""
import inspect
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

from pckit import clock, config, redact, selling, tidy  # noqa: E402
from pckit.cassette import Cassette  # noqa: E402
from pckit.fake import FakeAgent, FakePartnerCentral  # noqa: E402
from sandbox_window import context, contract, events, seed, snapshot  # noqa: E402
from sandbox_window.web.app import create_app  # noqa: E402
from tests.samples import create_body  # noqa: E402

SIZES = {"1440": (1440, 900), "phone": (390, 844)}
LEFTOVERS = ["Fernside Hardware", "Copperline Cycles", "Ashdown Veterinary", "Willow Lane Bakery", "Stonebridge Dental",
             "Harrow Street Books", "Pinewood Joinery", "Redfield Logistics", "Meadowbank Cafe"]


def stand_in(solution: bool = True, records: bool = True):
    settings = config.Settings(key_file=None, profile=None, data_dir=Path(tempfile.mkdtemp(prefix="sbw-look-")), source_product="Sandbox Window")
    fake = FakePartnerCentral(clock=clock.utcnow)
    if solution:
        fake.add_solution("S-1234567")
    fake.invitations.append({"Id": "engi-0123456789abc", "Status": "PENDING", "EngagementTitle": "Referral from AWS",
                             "PayloadType": "OpportunityInvitation", "ParticipantType": "RECEIVER"})
    fake.benefits.append({"Id": "b1", "Name": "Partner credits", "Status": "Active"})
    ctx = context.fake_context(settings, fake, agent=FakeAgent([FakeAgent.complete_result("Hello there")]), now=clock.utcnow)
    if not records:
        return ctx
    seed.seed(ctx, "week-of-pipeline")
    if solution:
        seed.seed(ctx, "revenue-month")
    junk = []
    for i, name in enumerate(LEFTOVERS):
        body = create_body(f"{name} (fictional)")
        body["PartnerOpportunityIdentifier"] = f"junk:look:{i}"
        junk.append(selling.create_opportunity(ctx.settings, body, client=ctx.selling)["Id"])
    tidy.close_many(ctx.settings, [{"Id": i} for i in junk[:2]], client=ctx.selling)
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


def serve(ctx, showcase: bool):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    kwargs = {"showcase": showcase} if "showcase" in inspect.signature(create_app).parameters else {}
    srv = uvicorn.Server(uvicorn.Config(create_app(ctx, port=port, **kwargs), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)
    return srv, f"http://127.0.0.1:{port}"


def check_masked(page, path: str) -> None:
    text = page.inner_text("body")
    if redact.mask_text(text) != text:
        raise SystemExit(f"An account number is shown unmasked on {path}. No picture was kept for it.")


def main(out_dir: str, showcase: bool) -> int:
    from playwright.sync_api import sync_playwright
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    main_ctx, empty_ctx, nosol_ctx = stand_in(), stand_in(records=False), stand_in(solution=False)
    servers = [serve(c, showcase) for c in (main_ctx, empty_ctx, nosol_ctx)]
    (main_srv, main_base), (empty_srv, empty_base), (nosol_srv, nosol_base) = servers
    oid = main_ctx.store.lookup("opportunity", "kestrel-logistics")["remote_id"]
    fresh = main_ctx.store.lookup("opportunity", "harbour-loom")["remote_id"]
    pages = {"board": (main_base, "/"), "board-everything": (main_base, "/?all=1"), "board-empty": (empty_base, "/"),
             "board-no-solution": (nosol_base, "/"), "opportunity": (main_base, f"/o/{oid}"), "invitations": (main_base, "/invitations"),
             "benefits": (main_base, "/benefits"), "revenue": (main_base, "/revenue"), "events": (main_base, "/events"),
             "sessions": (main_base, "/sessions"), "session": (main_base, "/sessions/morning-run"), "seed": (main_base, "/seed"),
             "contract": (main_base, "/contract"), "about": (main_base, "/about"), "missing-record": (main_base, "/o/O999"),
             "invitations-empty": (empty_base, "/invitations"), "revenue-empty": (empty_base, "/revenue"),
             "events-empty": (empty_base, "/events"), "sessions-empty": (empty_base, "/sessions")}
    written = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for size_name, (w, h) in SIZES.items():
            page = browser.new_context(viewport={"width": w, "height": h}).new_page()
            def shot(name):
                file = out / f"{name}-{size_name}.png"
                page.screenshot(path=str(file), full_page=True)
                written.append(file)
            for name, (base, path) in pages.items():
                page.goto(base + path)
                page.wait_for_load_state("networkidle")
                check_masked(page, path)
                shot(name)
            page.goto(main_base + f"/o/{oid}")
            page.get_by_test_id("play-approve").click()
            shot("confirm-step")
            page.get_by_test_id("confirm-no").click()
            page.goto(main_base + "/seed")
            page.get_by_test_id("preview-launch-day").click()
            page.wait_for_load_state("networkidle")
            shot("seed-preview")
            page.goto(main_base + f"/o/{fresh}")
            page.get_by_test_id("play-action-required").click()
            page.get_by_test_id("confirm-yes").click()
            page.wait_for_load_state("networkidle")
            shot("error-comments-needed")
            page.fill('[data-testid="comments"]', "Add the pilot start date.")
            page.get_by_test_id("play-action-required").click()
            page.get_by_test_id("confirm-yes").click()
            page.wait_for_load_state("networkidle")
            check_masked(page, "play result")
            shot("play-result")
            page.goto(main_base + "/?all=1")
            page.get_by_test_id("more-Prospect").click()
            shot("board-show-more")
        browser.close()
    for srv, _ in servers:
        srv.should_exit = True
    for f in written:
        print(f)
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(main(args[0] if args else "pictures", "--showcase" in sys.argv))
