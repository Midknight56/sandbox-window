"""The look, measured in a headless browser at three sizes: the glass pane, the tabs, the signal colour, contrast, offline fonts."""
import socket
import threading
import time

import pytest
import uvicorn

from pckit import clock, config
from pckit.fake import FakeAgent, FakePartnerCentral
from sandbox_window import context, seed
from sandbox_window.web.app import create_app
from tests.e2e.conftest import MIN_FREE_GB, VIEWPORTS, free_gb, measure
from tests.e2e.test_e2e import PAGES, go, opportunity_id

CONTRAST_MIN = 4.5
SCREENS = PAGES + ["detail", "missing", "board-everything"]
RESULTS = {"contrast_min": 99.0, "contrast_where": "", "text_nodes": 0}


def open_screen(v, name):
    if name == "detail":
        return go(v, "/o/" + opportunity_id(v, "harbour-loom"))
    if name == "missing":
        v["allowed"].append(r"status of 404")
        return go(v, "/o/O999")
    if name == "board-everything":
        return go(v, "/?all=1")
    return go(v, name)


PANE = """
() => {
  const you = document.querySelector('[data-testid="side-you"]').getBoundingClientRect();
  const aws = document.querySelector('[data-testid="side-aws"]').getBoundingClientRect();
  const el = document.querySelector('.glass-pane');
  if (!el) return {missing: true};
  const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
  const blur = (cs.backdropFilter || cs.webkitBackdropFilter || 'none');
  const stacked = innerWidth <= 900;
  const covered = [];
  for (const c of document.querySelectorAll('a, button, input, textarea, select, .card, .row, .msg, .stat, h2, h3, table, .notice')) {
    const b = c.getBoundingClientRect();
    if (b.width === 0 || b.height === 0 || (c.checkVisibility && !c.checkVisibility())) continue;
    const hit = Math.min(r.right, b.right) - Math.max(r.left, b.left) > 0.5 && Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top) > 0.5;
    if (hit && !c.contains(el) && !el.contains(c)) covered.push((c.getAttribute('data-testid') || c.className || c.tagName) + '');
  }
  return {blur, stacked, w: r.width, h: r.height, left: r.left, right: r.right, top: r.top, bottom: r.bottom, display: cs.display,
          youRight: you.right, awsLeft: aws.left, youBottom: you.bottom, awsTop: aws.top, covered,
          edge: cs.borderLeftWidth + '/' + cs.borderRightWidth, image: cs.backgroundImage};
}
"""


@pytest.mark.parametrize("screen", SCREENS)
def test_e2e_the_glass_pane_is_thick_frosted_and_covers_nothing(view, screen):
    open_screen(view, screen)
    p = view["page"].evaluate(PANE)
    assert not p.get("missing"), "there is no .glass-pane on the page"
    assert "blur" in p["blur"], f"the pane does not frost what is behind it ({p['blur']})"
    assert p["image"] != "none", "the pane has no light streaks or edges"
    assert p["covered"] == [], f"the pane covers {p['covered']}"
    if p["stacked"]:                                  # a phone: the pane lies flat between the two sides
        assert p["h"] >= 24 and p["w"] >= view["size"][0] - 2
        assert p["top"] >= p["youBottom"] - 1 and p["bottom"] <= p["awsTop"] + 1
    else:                                             # a desktop: a thick vertical pane between the sides
        assert p["w"] >= 48 and p["h"] >= 300
        assert p["left"] >= p["youRight"] - 1 and p["right"] <= p["awsLeft"] + 1


TABS = """
() => Array.from(document.querySelectorAll('nav [data-testid^="nav-"]')).map(a => {
  const cs = getComputedStyle(a);
  return {key: a.dataset.testid, current: a.getAttribute('aria-current') === 'page', top: cs.borderTopWidth, left: cs.borderLeftWidth,
          bottom: cs.borderBottomWidth, bottomColour: cs.borderBottomColor, bg: cs.backgroundColor, radius: cs.borderTopLeftRadius};
})
"""


def test_e2e_the_page_links_are_plain_tabs_with_an_underline_on_the_active_one(view):
    go(view, "/revenue")
    tabs = view["page"].evaluate(TABS)
    assert len(tabs) == 9
    for t in tabs:
        assert t["top"] == "0px" and t["left"] == "0px", f"{t['key']} is boxed"
        assert t["bg"] in ("rgba(0, 0, 0, 0)", "transparent"), f"{t['key']} has a fill"
        if t["current"]:
            assert float(t["bottom"][:-2]) >= 2 and t["bottomColour"] != "rgba(0, 0, 0, 0)"
        else:
            assert float(t["bottom"][:-2]) == 0 or t["bottomColour"] == "rgba(0, 0, 0, 0)"
    assert [t["key"] for t in tabs if t["current"]] == ["nav-revenue"]


STRIP = """
() => {
  const n = id => { const e = document.querySelector('[data-testid="' + id + '"]'); return e ? parseInt(e.textContent.trim(), 10) : null; };
  const stage = document.querySelectorAll('[data-testid^="card-"]').length;
  const review = id => { const e = document.querySelector('[data-testid="review-' + id + '"] .count'); return e ? parseInt(e.textContent.trim(), 10) : null; };
  const hidden = document.querySelector('[data-testid="hidden-count"]');
  return {records: n('stat-records'), hidden: n('stat-hidden'), approved: n('stat-approved'), ar: n('stat-action-required'),
          cards: stage, reviewApproved: review('Approved'), reviewAr: review('Action-Required'),
          hiddenText: hidden ? parseInt(hidden.textContent.trim(), 10) : 0,
          strip: !!document.querySelector('[data-testid="stats"]')};
}
"""


@pytest.mark.parametrize("path", ["/", "/?all=1"])
def test_e2e_the_strip_of_three_numbers_is_read_from_the_board_data(view, path):
    go(view, path)
    s = view["page"].evaluate(STRIP)
    assert s["strip"], "no strip of key numbers above the board"
    assert s["records"] == s["cards"]
    assert s["approved"] == s["reviewApproved"] and s["ar"] == s["reviewAr"] == 2
    assert (s["hidden"] or 0) == s["hiddenText"]
    assert measure(view["page"]) == []


def test_e2e_only_the_board_has_the_strip(view):
    go(view, "/about")
    assert view["page"].get_by_test_id("stats").count() == 0


CORAL = """
() => {
  const coral = getComputedStyle(document.documentElement).getPropertyValue('--signal').trim();
  const probe = document.createElement('i'); probe.style.color = coral; document.body.appendChild(probe);
  const want = getComputedStyle(probe).color; probe.remove();
  const bad = [];
  for (const e of document.body.querySelectorAll('*')) {
    const cs = getComputedStyle(e), r = e.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const uses = [cs.color, cs.backgroundColor, cs.borderTopColor, cs.borderLeftColor, cs.borderBottomColor].includes(want)
      || (cs.backgroundImage || '').includes(want);
    if (!uses) continue;
    const ok = e.closest('[data-testid="review-Action-Required"], [data-testid^="asked-"], [data-testid="stat-ar"]');
    const text = (e.textContent || '').includes('Action Required');
    const lamp = e.closest('[data-testid="review-Action-Required"]');
    if (!ok && !text && !lamp) bad.push((e.getAttribute('data-testid') || e.className || e.tagName) + ' ' + (e.textContent || '').trim().slice(0, 30));
  }
  return {want, bad};
}
"""


@pytest.mark.parametrize("screen", ["/", "/?all=1", "detail", "/seed", "/events", "missing", "/revenue"])
def test_e2e_the_coral_signal_is_only_for_action_required(view, screen):
    open_screen(view, screen)
    r = view["page"].evaluate(CORAL)
    assert r["want"].startswith("rgb"), "the theme has no --signal colour"
    assert r["bad"] == [], f"coral used for something else: {r['bad']}"


CONTRAST = """
() => {
  function parse(c) { const m = c.match(/rgba?\\(([^)]+)\\)/); const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
  function over(top, bottom) { const a = top[3]; return [top[0]*a + bottom[0]*(1-a), top[1]*a + bottom[1]*(1-a), top[2]*a + bottom[2]*(1-a), 1]; }
  function lum(c) { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); }
  function background(el) {
    const chain = [];
    for (let e = el; e; e = e.parentElement) chain.push(e);
    let base = [255, 255, 255, 1];
    for (const e of chain.reverse()) {
      const bg = getComputedStyle(e).backgroundColor;
      if (bg && bg !== 'transparent') base = over(parse(bg), base);
    }
    return base;
  }
  const out = {min: 99, where: '', nodes: 0, fails: []};
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const el = n.parentElement;
    if (!el || seen.has(el) || !n.textContent.trim()) continue;
    if (['SCRIPT', 'STYLE'].includes(el.tagName)) continue;
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (cs.visibility === 'hidden' || cs.display === 'none' || r.width === 0 || r.height === 0) continue;
    if (el.closest('[hidden]')) continue;
    seen.add(el);
    const bg = background(el);
    const fg = over(parse(cs.color), bg);
    const op = parseFloat(cs.opacity);
    if (op < 1) out.fails.push((el.getAttribute('data-testid') || el.className || el.tagName) + ' uses opacity');
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    out.nodes += 1;
    if (ratio < out.min) { out.min = ratio; out.where = (el.getAttribute('data-testid') || el.className || el.tagName) + ': ' + n.textContent.trim().slice(0, 30); }
    if (ratio < 4.5) out.fails.push((el.getAttribute('data-testid') || el.className || el.tagName) + ' "' + n.textContent.trim().slice(0, 30) + '" ' + ratio.toFixed(2));
  }
  return out;
}
"""


@pytest.mark.parametrize("screen", SCREENS)
def test_e2e_text_keeps_a_contrast_of_four_and_a_half_to_one(view, screen):
    open_screen(view, screen)
    r = view["page"].evaluate(CONTRAST)
    assert r["nodes"] > 5
    RESULTS["text_nodes"] += r["nodes"]
    if r["min"] < RESULTS["contrast_min"]:
        RESULTS["contrast_min"], RESULTS["contrast_where"] = r["min"], f"{screen} {view['name']} {r['where']}"
    assert r["fails"] == [], r["fails"]


def test_e2e_the_contrast_check_can_fail(view):
    """The check is not blind: light grey text on white is caught."""
    go(view, "/about")
    view["page"].evaluate("document.querySelector('p').style.color = '#bbbbbb'")
    assert view["page"].evaluate(CONTRAST)["fails"]


INITIALS = """
() => Array.from(document.querySelectorAll('[data-testid^="card-"]')).map(card => {
  const c = card.querySelector('.initials'), a = card.getBoundingClientRect();
  if (!c) return {id: card.dataset.testid, missing: true};
  const b = c.getBoundingClientRect();
  const name = card.querySelector('strong').textContent.trim();
  const want = name.replace(/\\(fictional\\)/, '').trim().split(/\\s+/).slice(0, 2).map(w => w[0].toUpperCase()).join('');
  return {id: card.dataset.testid, text: c.textContent.trim(), want, inside: b.left >= a.left && b.right <= a.right && b.top >= a.top && b.bottom <= a.bottom,
          round: getComputedStyle(c).borderTopLeftRadius, w: b.width, h: b.height, text_fits: c.scrollWidth <= c.clientWidth + 1};
})
"""


def test_e2e_every_board_card_has_an_initials_circle_that_fits(view):
    go(view, "/")
    cards = view["page"].evaluate(INITIALS)
    assert len(cards) == 16
    for c in cards:
        assert not c.get("missing"), c
        assert c["text"] == c["want"] and c["inside"] and c["text_fits"], c
        assert abs(c["w"] - c["h"]) < 1 and c["w"] >= 24, c
    assert measure(view["page"]) == []


def test_e2e_the_review_chip_on_a_card_is_a_chip(view):
    go(view, "/")
    chip = view["page"].locator('[data-testid^="card-"] .chip').first
    assert chip.count() == 1
    assert float(chip.evaluate("e => parseFloat(getComputedStyle(e).borderTopLeftRadius)")) >= 8


def test_e2e_the_aws_side_is_the_deep_teal_with_review_counts_as_dark_rows(view):
    go(view, "/")
    page = view["page"]
    side = page.get_by_test_id("side-aws").evaluate("e => getComputedStyle(e).backgroundColor")
    r, g, b = [int(x) for x in side[side.index("(") + 1:side.index(")")].split(",")[:3]]
    assert 0.2126 * r + 0.7152 * g + 0.0722 * b < 90 and g > r and b > r, f"the AWS side is not deep teal ({side})"
    row = page.get_by_test_id("review-Approved")
    box, count = row.bounding_box(), row.locator(".count").bounding_box()
    assert count["x"] + count["width"] > box["x"] + box["width"] - 24, "the count is not at the right end of its row"
    assert row.evaluate("e => getComputedStyle(e).backgroundColor") != "rgba(0, 0, 0, 0)"


def test_e2e_the_asked_for_changes_cards_carry_a_coral_tag(view):
    go(view, "/")
    tags = view["page"].locator('[data-testid^="asked-"] .tag')
    assert tags.count() == 2
    for i in range(2):
        assert tags.nth(i).inner_text().strip() == "Action Required"
    assert measure(view["page"]) == []


# -- fonts and the outside world ------------------------------------------------------------------------

def test_e2e_the_page_loads_with_no_outside_request_and_its_own_font(browser, server):
    outside, fonts = [], []
    page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
    def seen(request):
        if not request.url.startswith(server["base"]) and not request.url.startswith("data:"):
            outside.append(request.url)
        if request.url.endswith(".woff2"):
            fonts.append(request.url)
    page.on("request", seen)
    page.route("**/*", lambda route: route.abort() if not route.request.url.startswith((server["base"], "data:")) else route.continue_())
    for path in PAGES:
        page.goto(server["base"] + path)
        page.wait_for_load_state("networkidle")
    assert outside == []
    assert fonts, "no font file was loaded from the app itself"
    assert page.evaluate("document.fonts.check('16px Nunito')") and page.evaluate("Array.from(document.fonts).some(f => f.status === 'loaded')")
    assert "Nunito" in page.evaluate("getComputedStyle(document.body).fontFamily")


# -- empty Committed and Launched ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def server_without_solution(tmp_path_factory):
    """A Sandbox like the real one today: no valid solution, so Committed and Launched are empty with their line."""
    if free_gb() < MIN_FREE_GB:
        pytest.skip("Less than 8 GB of memory is free.")
    settings = config.Settings(key_file=None, profile=None, data_dir=tmp_path_factory.mktemp("e2e-nosol"), source_product="Sandbox Window")
    fake = FakePartnerCentral(clock=clock.utcnow)
    ctx = context.fake_context(settings, fake, agent=FakeAgent([]), now=clock.utcnow)
    seed.seed(ctx, "week-of-pipeline")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(ctx, port=port), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(timeout=5)


@pytest.mark.parametrize("name", ["laptop", "desktop", "phone"])
def test_e2e_committed_and_launched_sit_in_the_row_as_dashed_empty_columns(browser, server_without_solution, name):
    width, height = VIEWPORTS[name]
    page = browser.new_context(viewport={"width": width, "height": height}).new_page()
    page.goto(server_without_solution + "/")
    page.wait_for_load_state("networkidle")
    for stage in ("Committed", "Launched"):
        line = page.get_by_test_id(f"why-empty-{stage}")
        assert line.inner_text().strip() == "Empty for now. AWS asks for a valid solution first."
        assert line.evaluate("e => getComputedStyle(e).borderTopStyle") == "dashed"
        column = page.get_by_test_id(f"stage-{stage}").bounding_box()
        assert column["height"] < 220, "an empty column should stay small"
    if name != "phone":
        tops = {s: page.get_by_test_id(f"stage-{s}").bounding_box()["y"] for s in ("Prospect", "Committed", "Launched")}
        assert max(tops.values()) - min(tops.values()) < 4 or name == "laptop", tops
    assert measure(page) == []
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_e2e_the_empty_column_line_is_still_true_after_a_solution_appears(view):
    """The e2e Sandbox has a valid solution, so the line is not shown at all."""
    go(view, "/")
    assert view["page"].get_by_test_id("why-empty-Committed").count() == 0


# -- full height pane, the strip as one frosted bar across, soft glass -----------------------------------

FULL = """
() => {
  const r = e => e.getBoundingClientRect();
  const head = r(document.querySelector('header.top')), pane = r(document.querySelector('.glass-pane')), aws = r(document.querySelector('[data-testid="side-aws"]'));
  const doc = document.documentElement.scrollHeight;
  return {headBottom: head.bottom, paneTop: pane.top, paneBottom: pane.bottom, awsTop: aws.top, awsBottom: aws.bottom, doc};
}
"""


@pytest.mark.parametrize("screen", ["/", "/?all=1", "detail", "/seed", "/about", "/events"])
def test_e2e_the_pane_and_the_teal_side_run_from_the_header_to_the_bottom(view, screen):
    if view["name"] == "phone":
        pytest.skip("on a phone the two sides stack")
    open_screen(view, screen)
    f = view["page"].evaluate(FULL)
    assert abs(f["paneTop"] - f["headBottom"]) <= 1.5, f"the pane starts {f['paneTop'] - f['headBottom']:.0f}px under the header"
    assert abs(f["awsTop"] - f["headBottom"]) <= 1.5, f"the teal side starts {f['awsTop'] - f['headBottom']:.0f}px under the header"
    assert f["paneBottom"] >= f["doc"] - 1.5 and f["awsBottom"] >= f["doc"] - 1.5, "the pane or the teal side stops short of the bottom"


STRIPBOX = """
() => {
  const s = document.querySelector('[data-testid="stats"]');
  if (!s) return {missing: true};
  const r = s.getBoundingClientRect(), cs = getComputedStyle(s);
  const pane = document.querySelector('.glass-pane').getBoundingClientRect(), aws = document.querySelector('[data-testid="side-aws"]').getBoundingClientRect();
  const overlap = o => Math.min(r.right, o.right) - Math.max(r.left, o.left) > 1 && Math.min(r.bottom, o.bottom) - Math.max(r.top, o.top) > 1;
  const blocked = [];
  for (const e of document.querySelectorAll('h2, h3, p, a, button, input, textarea, .card, .row, .review-row, .btn, .sub, .count')) {
    if (s.contains(e) || e.contains(s)) continue;
    const b = e.getBoundingClientRect();
    if (b.width === 0 || b.height === 0 || (e.checkVisibility && !e.checkVisibility())) continue;
    if (Math.min(r.right, b.right) - Math.max(r.left, b.left) > 1 && Math.min(r.bottom, b.bottom) - Math.max(r.top, b.top) > 1)
      blocked.push((e.getAttribute('data-testid') || e.className || e.tagName) + ' ' + (e.textContent || '').trim().slice(0, 24));
  }
  const nums = Array.from(s.querySelectorAll('.stat')).map(e => e.getBoundingClientRect());
  return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, vw: innerWidth, blur: cs.backdropFilter || 'none', z: cs.zIndex,
          overPane: overlap(pane), overAws: overlap(aws), blocked, lastStatRight: Math.max(...nums.map(n => n.right)), paneLeft: pane.left,
          position: cs.position};
}
"""


@pytest.mark.parametrize("path", ["/", "/?all=1"])
def test_e2e_the_strip_is_one_frosted_bar_across_the_pane_and_the_teal_side(view, path):
    go(view, path)
    s = view["page"].evaluate(STRIPBOX)
    assert not s.get("missing")
    assert s["blocked"] == [], f"the strip lies over {s['blocked']}"
    if view["name"] == "phone":
        assert s["left"] >= 15.5 and s["right"] <= s["vw"] - 15.5
        return
    assert "blur" in s["blur"], "the strip is not frosted"
    assert s["left"] <= 20 and s["right"] >= s["vw"] - 20, "the strip does not lie across the page"
    assert s["overPane"] and s["overAws"], "the strip does not pass over the pane and the teal side"
    assert s["lastStatRight"] <= s["paneLeft"], "a number sits over the pane or the teal side"


STRIPTEXT = """
() => {
  function parse(c) { const m = c.match(/rgba?\\(([^)]+)\\)/); const p = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
  function over(t, b) { const a = t[3]; return [t[0]*a + b[0]*(1-a), t[1]*a + b[1]*(1-a), t[2]*a + b[2]*(1-a), 1]; }
  function lum(c) { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); }
  const strip = document.querySelector('[data-testid="stats"]');
  const bases = [parse(getComputedStyle(document.body).backgroundColor), parse(getComputedStyle(document.querySelector('[data-testid="side-aws"]')).backgroundColor)];
  const fills = [];
  for (let e = strip; e; e = e.parentElement) { const bg = getComputedStyle(e).backgroundColor; if (bg !== 'rgba(0, 0, 0, 0)') fills.push(parse(bg)); }
  const worst = {min: 99, where: ''};
  for (const el of strip.querySelectorAll('*')) {
    if (!Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    for (const base of bases) {
      let bg = base;
      for (const f of fills.slice().reverse()) bg = over(f, bg);
      const own = getComputedStyle(el).backgroundColor;
      const inner = own !== 'rgba(0, 0, 0, 0)' && !fills.some(f => f.join() === parse(own).join());
      if (inner) bg = over(parse(own), bg);
      const fg = over(parse(getComputedStyle(el).color), bg);
      const l1 = lum(fg), l2 = lum(bg), ratio = (Math.max(l1, l2) + .05) / (Math.min(l1, l2) + .05);
      if (ratio < worst.min) { worst.min = ratio; worst.where = el.textContent.trim().slice(0, 24); }
    }
  }
  return worst;
}
"""


@pytest.mark.parametrize("path", ["/", "/?all=1"])
def test_e2e_text_on_the_strip_keeps_its_contrast_even_over_the_teal(view, path):
    go(view, path)
    w = view["page"].evaluate(STRIPTEXT)
    RESULTS["strip_min"] = min(w["min"], RESULTS.get("strip_min", 99))
    assert w["min"] >= CONTRAST_MIN, w


def test_e2e_the_pale_glow_left_of_the_pane_is_behind_the_cards(view):
    if view["name"] == "phone":
        pytest.skip("on a phone the pane lies flat")
    go(view, "/")
    glow = view["page"].evaluate("getComputedStyle(document.querySelector('[data-testid=\"side-you\"]')).backgroundImage")
    assert "gradient" in glow, "no soft light on the You side"
    assert measure(view["page"]) == []


@pytest.fixture(scope="module", autouse=True)
def _print_contrast_numbers():
    yield
    print(f"\nCONTRAST NUMBERS: lowest body text {RESULTS['contrast_min']:.2f} to 1 at {RESULTS['contrast_where']} "
          f"({RESULTS['text_nodes']} text boxes measured); lowest on the strip {RESULTS.get('strip_min', 0):.2f} to 1")
