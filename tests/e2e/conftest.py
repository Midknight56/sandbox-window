"""A running copy of the app on the in memory Sandbox, and a headless browser. No window is shown."""
import ctypes
import sys
import re
import socket
import threading
import time

import pytest
import uvicorn

from pckit import clock, config
from pckit.cassette import Cassette
from pckit.fake import FakeAgent, FakePartnerCentral
from sandbox_window import context, contract, events, seed
from sandbox_window.web.app import create_app

VIEWPORTS = {"laptop": (1366, 768), "desktop": (1920, 1080), "phone": (390, 844)}
MIN_FREE_GB = 8


def free_gb() -> float:
    """Free memory in GB. Windows: GlobalMemoryStatusEx. Linux: /proc/meminfo. Another system: unknown, so plenty (the tests then run)."""
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("avail", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong),
                        ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ave", ctypes.c_ulonglong)]
        s = Status()
        s.length = ctypes.sizeof(Status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return s.avail / 1024 ** 3
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 ** 2
    except OSError:
        pass
    return float("inf")


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    if free_gb() < MIN_FREE_GB:
        pytest.skip(f"Less than {MIN_FREE_GB} GB of memory is free. The browser tests wait.")
    settings = config.Settings(key_file=None, profile=None, data_dir=tmp_path_factory.mktemp("e2e"), source_product="Sandbox Window")
    fake = FakePartnerCentral(clock=clock.utcnow)
    fake.add_solution("S-1234567")
    fake.invitations.append({"Id": "engi-0123456789abc", "Status": "PENDING", "EngagementTitle": "Referral from AWS",
                             "PayloadType": "OpportunityInvitation", "ParticipantType": "RECEIVER"})
    fake.benefits.append({"Id": "b1", "Name": "Partner credits", "Status": "Active"})
    ctx = context.fake_context(settings, fake, agent=FakeAgent([FakeAgent.complete_result("Hello there")]), now=clock.utcnow)
    seed.seed(ctx, "week-of-pipeline")
    seed.seed(ctx, "revenue-month")
    # Leftovers that are not part of the seed set: hidden by default, shown with one control, folded when closed.
    from pckit import selling, tidy
    from tests.samples import create_body
    junk = []
    for i in range(9):
        body = create_body(f"Leftover {i} (fictional)")
        body["PartnerOpportunityIdentifier"] = f"junk:e2e:{i}"
        junk.append(selling.create_opportunity(ctx.settings, body, client=ctx.selling)["Id"])
    tidy.close_many(ctx.settings, [{"Id": i} for i in junk[:2]], client=ctx.selling)
    events.collect(ctx, events.Poller(ctx, since="2000-01-01T00:00:00+00:00"))
    contract.run(ctx, only="hello")
    sessions = settings.data_dir / "sessions"
    sessions.mkdir()
    Cassette(sessions / "demo.jsonl", "record").record(
        "mcp", "partnercentral-agents-mcp", "tools/call:sendMessage",
        {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [{"type": "text", "text": "Hi there"}]}}},
        FakeAgent.approval_result("real", "t1"))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config_ = uvicorn.Config(create_app(ctx, port=port), host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(config_)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.1)
    yield {"base": f"http://127.0.0.1:{port}", "ctx": ctx}
    srv.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser():
    """One browser for each test file. Playwright keeps an event loop running while it is open, and that breaks
    `asyncio.run` in the tests that come after (they run in the same process). Closing it after each file ends the loop."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture(params=list(VIEWPORTS))
def view(request, browser, server):
    """A page at one of the three sizes. Fails the test on any console error or page error."""
    width, height = VIEWPORTS[request.param]
    context_ = browser.new_context(viewport={"width": width, "height": height})
    page = context_.new_page()
    problems: list[str] = []
    page.on("console", lambda m: problems.append(f"console {m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
    # A test that expects the app to answer 400 or 404 adds a pattern here. Chrome logs that status as a console error.
    allowed: list[str] = []
    yield {"page": page, "name": request.param, "size": (width, height), "base": server["base"], "ctx": server["ctx"],
           "allowed": allowed}
    context_.close()
    unexpected = [p for p in problems if not any(re.search(a, p) for a in allowed)]
    assert not unexpected, unexpected


MEASURE = """
() => {
  const vw = window.innerWidth;
  const sel = 'a[data-testid], button, input:not([type=hidden]), textarea, select';
  const els = Array.from(document.querySelectorAll(sel)).filter(e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden';
  });
  const name = e => e.getAttribute('data-testid') || e.id || e.tagName.toLowerCase();
  const fails = [];
  const boxes = els.map(e => ({e, r: e.getBoundingClientRect()}));
  for (const {e, r} of boxes) {
    const cs = getComputedStyle(e);
    if (r.left < 15.5) fails.push(name(e) + ': closer than 16px to the left edge (' + r.left.toFixed(1) + ')');
    if (r.right > vw - 15.5) fails.push(name(e) + ': closer than 16px to the right edge (' + (vw - r.right).toFixed(1) + ')');
    if (e.scrollWidth > e.clientWidth + 1 && e.tagName !== 'TEXTAREA' && e.tagName !== 'INPUT') fails.push(name(e) + ': text overflows its box');
    for (const side of ['Left', 'Right', 'Top', 'Bottom']) {
      if (parseFloat(cs['padding' + side]) < 7.99) fails.push(name(e) + ': padding ' + side.toLowerCase() + ' is under 8px');
    }
  }
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
      const dx = Math.max(a.r.left - b.r.right, b.r.left - a.r.right, 0);
      const dy = Math.max(a.r.top - b.r.bottom, b.r.top - a.r.bottom, 0);
      const gap = Math.hypot(dx, dy);
      if (gap < 11.5) fails.push(name(a.e) + ' and ' + name(b.e) + ': ' + gap.toFixed(1) + 'px apart (12px needed)');
    }
  }
  if (document.documentElement.scrollWidth > vw + 1) fails.push('page: scrolls sideways');
  return fails;
}
"""


def measure(page) -> list[str]:
    return page.evaluate(MEASURE)
