"""The try-it folder in a headless browser, opened from files: offline, no dead control, quick, no cut word, good spacing.
No window is shown. Every request that is not a file is counted and must be 0."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.e2e.conftest import MEASURE, VIEWPORTS, free_gb
from tests.e2e.test_e2e_words import CUT

ROOT = Path(__file__).resolve().parents[2]
WALK = [f"step-{i:02d}.html" for i in range(1, 17)]
SAMPLE = ["index.html"] + WALK + ["board.html", "events.html", "seed.html", "contract.html", "about.html", "sessions-morning-run.html"]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("tryit-e2e") / "try-it"
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "build_try_it.py"), "--out", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    return out


@pytest.fixture(params=list(VIEWPORTS))
def tab(request, browser, folder):
    if free_gb() < 8:
        pytest.skip("Less than 8 GB of memory is free. The browser tests wait.")
    width, height = VIEWPORTS[request.param]
    context = browser.new_context(viewport={"width": width, "height": height})
    outside, problems = [], []
    context.route(re.compile(r"^(?!file:).*"), lambda route: (outside.append(route.request.url), route.abort()))   # nothing may leave
    page = context.new_page()
    page.on("request", lambda r: outside.append(r.url) if not r.url.startswith(("file:", "data:")) else None)
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    yield {"page": page, "folder": folder, "name": request.param, "outside": outside}
    context.close()
    assert not outside, f"requests left the folder: {outside[:3]}"
    assert not problems, problems


def open_(tab, name):
    tab["page"].goto((tab["folder"] / name).as_uri())
    tab["page"].wait_for_load_state("load")
    tab["page"].evaluate("document.fonts.ready")


@pytest.mark.parametrize("name", SAMPLE)
def test_page_opens_offline_and_loads_in_under_2_seconds(tab, name):
    open_(tab, name)
    ms = tab["page"].evaluate("() => { const t = performance.getEntriesByType('navigation')[0]; return t.loadEventEnd - t.startTime; }")
    assert ms < 2000, f"{name} took {ms:.0f} ms"
    assert tab["page"].evaluate("document.body.innerText.length") > 100


def test_every_page_of_the_folder_opens_with_no_request_out_and_no_dead_link(tab):
    page, folder = tab["page"], tab["folder"]
    seen = set()
    queue = ["index.html"]
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        open_(tab, name)
        hrefs = page.evaluate("Array.from(document.querySelectorAll('a[href]')).map(a => a.getAttribute('href'))")
        for h in hrefs:
            assert not h.startswith(("http", "//", "/")), f"{name}: {h}"
            target = h.split("#")[0]
            if not target:                       # a jump inside the page: its target must be there
                assert page.locator(f'[id="{h[1:]}"]').count() == 1, f"{name}: the jump {h} has no target"
                continue
            assert (folder / target).is_file(), f"{name}: dead link {h}"
            queue.append(target)
        buttons = page.evaluate("Array.from(document.querySelectorAll('button:not([hidden])')).map(b => b.dataset.more !== undefined ? 'more' : (b.type + ':' + b.textContent.trim()))")
        for b in buttons:
            assert b == "more" or b.startswith("button:Confirm") or b.startswith("button:Cancel"), f"{name}: a button that does nothing here: {b}"
    assert len(seen) >= 40, len(seen)


def test_the_show_more_button_works(tab):
    open_(tab, "board.html")
    page = tab["page"]
    more = page.locator("[data-more]:visible").first
    hidden_before = page.locator("a.card[hidden]").count()
    assert hidden_before > 0
    more.click()
    assert page.locator("a.card[hidden]").count() < hidden_before


def test_the_walk_goes_from_the_first_step_to_the_last_with_next(tab):
    page = tab["page"]
    open_(tab, "index.html")
    page.locator('[data-testid="start"]').click()
    for i in range(1, 17):
        assert page.url.endswith(f"step-{i:02d}.html"), page.url
        assert f"step {i} of 16" in page.inner_text('[data-testid="walk"]')
        page.locator('[data-testid="walk-next"]').click()
        page.wait_for_load_state("load")
    assert page.url.endswith("index.html")      # the last step goes back to the start


@pytest.mark.parametrize("name", SAMPLE)
def test_no_word_is_cut_and_nothing_scrolls_sideways(tab, name):
    open_(tab, name)
    assert tab["page"].evaluate("Array.from(document.querySelectorAll('pre.term')).filter(e => e.scrollWidth > e.clientWidth + 1).length") == 0, \
        f"{name}: a long word is cut in a terminal block"
    result = tab["page"].evaluate(CUT)
    assert result["tokens"] > 5
    assert not result["fails"], result["fails"][:5]
    assert tab["page"].evaluate("document.documentElement.scrollWidth") <= VIEWPORTS[tab["name"]][0] + 1


@pytest.mark.parametrize("name", SAMPLE)
def test_spacing_of_controls(tab, name):
    open_(tab, name)
    fails = tab["page"].evaluate(MEASURE)
    assert not fails, fails[:6]


def test_the_offline_check_can_see_a_request_that_leaves(browser, tmp_path):
    """A control for the offline test: a page that asks for an outside picture is caught."""
    page_file = tmp_path / "probe.html"
    page_file.write_text('<!doctype html><title>x</title><img src="https://example.invalid/x.png"><p>' + "word " * 30 + "</p>", encoding="utf-8")
    context = browser.new_context()
    seen = []
    context.route(re.compile(r"^(?!file:).*"), lambda route: (seen.append(route.request.url), route.abort()))
    page = context.new_page()
    page.goto(page_file.as_uri())
    page.wait_for_load_state("load")
    context.close()
    assert seen == ["https://example.invalid/x.png"]


def test_the_replay_page_formats_an_answer_exactly_like_the_app(browser, tmp_path):
    """The same small formatter in Python (the app) and in JavaScript (the replay page): the same DOM for every kind of answer."""
    from pckit.cassette import Cassette
    from pckit.fake import FakeAgent
    from sandbox_window import replay_export, richtext
    samples = [
        "Opportunities are owned by another agent.\nYou have 1 Qualified opportunity:\n\n| Opp ID | Customer | Target Close Date | Expected Spend |\n|---|---|---|---|\n| O16579758 | Brightwater Cooperative | 2027-02-15 | $3,200 |",
        "<script>alert(1)</script> <img src=x onerror=alert(1)> \"q\" 'r' javascript:alert(1) [x](javascript:alert(1))",
        "| a | b |\n| 1 | 2 |",
        "| a | b |\n|---|---|\n| 1 | 2 | 3 |",
        "It is **done** for `O1` and **a-b/c:d**.\n- one\n- two **x**\n\nlast line",
    ]
    cassette = Cassette(tmp_path / "s.jsonl", "record")
    for i, text in enumerate(samples):
        ask = {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [{"type": "text", "text": f"q{i}"}], "catalog": "Sandbox"}}}
        cassette.record("mcp", "partnercentral-agents-mcp", "tools/call:sendMessage", ask, FakeAgent.complete_result(text))
    out = tmp_path / "site"
    replay_export.export(tmp_path / "s.jsonl", out)
    page = browser.new_page()
    page.goto((out / "index.html").as_uri())
    page.locator('[data-testid="all"]').click()
    got = page.evaluate("Array.from(document.querySelectorAll('#aws .answer')).map(e => e.outerHTML)")
    want = page.evaluate("htmls => htmls.map(h => { const d = document.createElement('div'); d.innerHTML = h; return d.firstChild.outerHTML; })",
                         [str(richtext.render(t)) for t in samples])
    page.close()
    assert len(got) == len(samples)
    assert got == want


@pytest.mark.parametrize("step, label, target", [("step-03.html", "Approve", "play-approve"), ("step-04.html", "Ask for changes", "play-action-required")])
def test_on_a_phone_the_banner_link_brings_the_named_button_into_view(tab, step, label, target):
    """The banner says which button to press. At 390 x 844 the button is below the screen: the name in the banner is a link that jumps to it."""
    if tab["name"] != "phone":
        pytest.skip("phone only")
    page = tab["page"]
    open_(tab, step)
    button = page.locator(f'[data-testid="{target}"]')
    before = button.bounding_box()
    assert before["y"] + before["height"] > 844, "the button is already in view: this test does not prove the jump"
    page.locator(".walk-jump").click()
    page.wait_for_timeout(300)
    box = button.bounding_box()
    bar = page.locator('[data-testid="walk"]').bounding_box()
    assert 0 <= box["y"] and box["y"] + box["height"] <= 844, box
    assert box["y"] >= bar["y"] + bar["height"] - 1 or bar["y"] + bar["height"] < 0 or bar["y"] < 0, "the sticky banner covers the button"
    assert page.locator(".walk-jump").inner_text() == label


def test_the_about_back_link_goes_back_to_where_the_reader_came_from(tab):
    page = tab["page"]
    open_(tab, "step-03.html")
    page.locator('[data-testid="nav-about"]').click()
    page.wait_for_load_state("load")
    assert page.url.endswith("about.html")
    page.locator('[data-testid="back"]').click()
    page.wait_for_load_state("load")
    assert page.url.endswith("step-03.html"), page.url


def test_opened_alone_the_about_back_link_leads_to_the_start(tab):
    page = tab["page"]
    open_(tab, "about.html")
    page.locator('[data-testid="back"]').click()
    page.wait_for_load_state("load")
    assert page.url.endswith("index.html"), page.url
