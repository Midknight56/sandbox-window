"""No word, date, id or masked number is cut across two lines, on every screen, at the three sizes.

Every run of characters without a space (a "token") that is shown on the page is measured. If one token
sits on more than one line, the browser broke it in the middle: "Committe" and "d". That fails the test.
"""
import pytest

from tests.e2e.conftest import MEASURE  # noqa: F401  (keeps the same fixtures in scope)
from tests.e2e.test_e2e import PAGES, go, opportunity_id

CUT = """
() => {
  const skip = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'NOSCRIPT']);
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const fails = [], owners = new Set();
  let tokens = 0;
  const describe = el => el.getAttribute('data-testid') || el.id || (el.tagName.toLowerCase() + (el.className ? '.' + String(el.className).split(' ')[0] : ''));
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const owner = node.parentElement;
    if (!owner || skip.has(owner.tagName)) continue;
    if (owner.closest('pre.term')) continue;   // a terminal block wraps a long address at its edge; test_try_it checks that it never scrolls sideways
    const style = getComputedStyle(owner);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const re = /\\S+/g;
    let m;
    while ((m = re.exec(node.textContent)) !== null) {
      const range = document.createRange();
      range.setStart(node, m.index);
      range.setEnd(node, m.index + m[0].length);
      const rects = Array.from(range.getClientRects()).filter(r => r.width > 0 && r.height > 0);
      if (!rects.length) continue;
      tokens += 1;
      owners.add(owner);
      const lines = new Set(rects.map(r => Math.round(r.top / 4)));
      if (lines.size > 1) fails.push(describe(owner) + ': "' + m[0] + '" is cut over ' + lines.size + ' lines');
    }
  }
  return {tokens, elements: owners.size, fails};
}
"""

MEASURED = {"tokens": 0, "elements": 0, "screens": 0}


def cut_words(page):
    return page.evaluate(CUT)


@pytest.mark.parametrize("path", PAGES + ["detail", "board-everything"])
def test_e2e_no_word_is_cut_on_any_screen(view, path):
    page = view["page"]
    if path == "detail":
        go(view, "/o/" + opportunity_id(view, "harbour-loom"))
    elif path == "board-everything":
        go(view, "/?all=1")
    else:
        go(view, path)
    result = cut_words(page)
    assert result["tokens"] > 5, "the page showed almost no text, so the check proves nothing"
    MEASURED["tokens"] += result["tokens"]
    MEASURED["elements"] += result["elements"]
    MEASURED["screens"] += 1
    assert result["fails"] == [], (view["name"], path, result["fails"])


def test_e2e_the_cut_word_check_can_fail(view):
    """The check itself must see a cut: a narrow box around one long word."""
    page = view["page"]
    go(view, "/about")
    page.evaluate("""() => { const d = document.createElement('div'); d.style.cssText = 'width:40px;word-break:break-all';
      d.textContent = 'Committed'; d.setAttribute('data-testid', 'probe'); document.body.appendChild(d); }""")
    result = cut_words(page)
    assert any("Committed" in f for f in result["fails"])


SIDEWAYS = """
() => {
  const fails = [], name = e => e.getAttribute('data-testid') || e.id || (e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : ''));
  let measured = 0;
  const all = Array.from(document.body.querySelectorAll('*')).filter(e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && !e.closest('[data-testid="raw-record"]');   // the Full record box may scroll
  });
  for (const e of all) {
    const cs = getComputedStyle(e);
    const boxy = ['TABLE', 'DIV', 'SECTION', 'ASIDE', 'MAIN', 'UL', 'OL', 'LI', 'TD', 'TH', 'TR', 'BODY', 'HTML'].includes(e.tagName);
    if (!boxy) continue;
    measured += 1;
    const clips = ['auto', 'scroll', 'hidden', 'clip'].includes(cs.overflowX);
    if (e.scrollWidth > e.clientWidth + 1 && (clips || e.tagName === 'HTML' || e.tagName === 'BODY')) {
      fails.push(name(e) + ': content is ' + e.scrollWidth + 'px wide in a ' + e.clientWidth + 'px box (' + cs.overflowX + ')');
    }
  }
  const table = Array.from(document.querySelectorAll('table')).filter(t => t.getBoundingClientRect().width > 0);
  for (const t of table) {
    const box = t.parentElement;
    if (t.getBoundingClientRect().width > box.clientWidth + 1) fails.push(name(t) + ': the table is wider than its box');
  }
  return {measured, tables: table.length, fails};
}
"""

SIDEWAYS_MEASURED = {"elements": 0, "tables": 0}


@pytest.mark.parametrize("path", PAGES + ["detail", "board-everything"])
def test_e2e_nothing_scrolls_sideways_or_is_clipped_on_a_phone(view, path):
    if view["name"] != "phone":
        pytest.skip("phone only")
    page = view["page"]
    if path == "detail":
        go(view, "/o/" + opportunity_id(view, "harbour-loom"))
    elif path == "board-everything":
        go(view, "/?all=1")
    else:
        go(view, path)
    result = page.evaluate(SIDEWAYS)
    SIDEWAYS_MEASURED["elements"] += result["measured"]
    SIDEWAYS_MEASURED["tables"] += result["tables"]
    assert result["fails"] == [], (path, result["fails"])
