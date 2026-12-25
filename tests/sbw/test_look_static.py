"""The look, checked with no browser: one theme, fonts as files, the showcase switch, the new parts in the markup."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sandbox_window import seed
from sandbox_window.web.app import create_app

WEB = Path(__file__).resolve().parents[2] / "src" / "sandbox_window" / "web"
CSS = (WEB / "static" / "app.css").read_text(encoding="utf-8")
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
PAGES = ["/", "/invitations", "/benefits", "/revenue", "/events", "/sessions", "/seed", "/contract", "/about"]
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(")


def root_block() -> str:
    start = CSS.index(":root")
    return CSS[start:CSS.index("}", start) + 1]


def test_theme_every_colour_is_a_named_value_in_one_block_at_the_top():
    outside = CSS.replace(root_block(), "")
    # the file's own opening comment may name colours; strip comments first
    outside = re.sub(r"/\*.*?\*/", "", outside, flags=re.S)
    assert COLOUR.findall(outside) == []
    assert CSS.lstrip().startswith("/*") and CSS.index(":root") < CSS.index("body")


def test_theme_radius_shadow_and_font_are_named_values_too():
    outside = re.sub(r"/\*.*?\*/", "", CSS.replace(root_block(), ""), flags=re.S)
    assert [v for v in re.findall(r"border-radius:\s*([^;]+);", outside) if not re.fullmatch(r"(var\(--[\w-]+\)\s*)+|0|50%", v.strip())] == []
    assert [v for v in re.findall(r"box-shadow:\s*([^;]+);", outside) if not re.fullmatch(r"var\(--[\w-]+\)|none", v.strip())] == []
    assert [v for v in re.findall(r"font-family:\s*([^;]+);", re.sub(r"@font-face\s*{[^}]*}", "", outside)) if not v.strip().startswith("var(")] == []


@pytest.mark.parametrize("name", ["base", "board", "about", "benefits", "contract", "events", "invitations", "opportunity",
                                  "revenue", "seed", "session", "sessions"])
def test_no_colour_or_style_written_in_a_template(name):
    text = (WEB / "templates" / f"{name}.html").read_text(encoding="utf-8")
    assert not re.search(r"\sstyle=", text) and "<style" not in text
    assert COLOUR.findall(text) == []


def test_fonts_are_files_in_the_repo_with_their_licence():
    faces = re.findall(r"@font-face\s*{[^}]*}", CSS)
    assert faces, "no @font-face: the fonts are not in the repo"
    for face in faces:
        url = re.search(r"url\(([^)]+)\)", face).group(1).strip("'\"")
        assert not url.startswith(("http", "//")), url
        assert (WEB / "static" / url.lstrip("/").removeprefix("static/")).is_file(), url
    licence = WEB / "static" / "fonts" / "LICENSE-Nunito.txt"
    assert licence.is_file() and "SIL OPEN FONT LICENSE" in licence.read_text(encoding="utf-8")


def test_no_outside_address_in_the_css():
    assert "http://" not in CSS and "https://" not in CSS and "@import" not in CSS


@pytest.fixture
def seeded(ctx):
    seed.seed(ctx, "week-of-pipeline")
    seed.seed(ctx, "revenue-month")
    return ctx


def web(ctx, **kw):
    return TestClient(create_app(ctx, port=PORT, **kw), base_url=BASE)


@pytest.mark.parametrize("path", PAGES + ["/o/O999"])
def test_the_pane_is_a_real_part_of_every_page(seeded, path):
    html = web(seeded).get(path).text
    assert 'class="glass-pane"' in html and "glass-line" not in html
    assert 'class="home" href="/"' in html                         # the name in the header links to the start
    assert 'class="mark"' in html                                 # the small mark in the header
    assert "<svg" in html and 'aria-hidden="true"' in html


def test_the_page_links_are_plain_tabs_not_boxed_buttons(seeded):
    html = web(seeded).get("/").text
    nav = re.search(r"<nav.*?</nav>", html, flags=re.S).group(0)
    assert 'class="btn' not in nav and 'class="tab' in nav
    assert nav.count('aria-current="page"') == 1


def test_the_board_strip_holds_the_real_numbers(seeded):
    html = web(seeded).get("/").text
    all_html = web(seeded).get("/?all=1").text
    def number(page, testid):
        return int(re.search(rf'data-testid="{testid}">\s*(\d+)', page).group(1))
    cards = len(re.findall(r'data-testid="card-O\d+"', html))
    assert number(html, "stat-records") == cards
    assert number(html, "stat-approved") == int(re.search(r'data-testid="review-Approved".*?(\d+)\s*</span>\s*</li>', html, flags=re.S).group(1))
    assert number(html, "stat-action-required") == int(re.search(r'data-testid="review-Action-Required".*?(\d+)\s*</span>\s*</li>', html, flags=re.S).group(1))
    hidden = int(re.search(r'data-testid="stat-hidden">\s*(\d+)', html).group(1))
    note = re.search(r'data-testid="hidden-count">\s*(\d+)', html)
    assert hidden == (int(note.group(1)) if note else 0)
    assert number(all_html, "stat-records") == len(re.findall(r'data-testid="card-O\d+"', all_html))
    assert 'data-testid="stat-hidden"' not in all_html or int(re.search(r'data-testid="stat-hidden">\s*(\d+)', all_html).group(1)) == 0


def test_the_strip_is_left_out_when_the_board_could_not_be_read(seeded, monkeypatch):
    from pckit import selling
    from pckit.errors import PcError
    def broken(*a, **k):
        raise PcError("The board could not be read.")
    monkeypatch.setattr(selling, "list_opportunities", broken)
    html = web(seeded).get("/").text
    assert 'data-testid="error"' in html and 'data-testid="stat-records"' not in html


def test_the_cards_carry_an_initials_circle(seeded):
    html = web(seeded).get("/").text
    assert re.search(r'<span class="initials" aria-hidden="true">HL</span>', html)        # Harbour Loom


def test_the_about_page_says_the_customer_names_are_invented(seeded):
    html = web(seeded).get("/about").text
    assert "names are invented" in html or "invented" in html and "customer names" in html


@pytest.mark.parametrize("path", PAGES + ["/?all=1"])
def test_showcase_hides_the_word_fictional_and_demo_on_every_page(seeded, path):
    plain = web(seeded).get(path).text
    shown = web(seeded, showcase=True).get(path).text
    assert "(fictional)" not in shown and "demo" not in shown.lower()
    if path in ("/", "/?all=1", "/revenue"):
        assert "(fictional)" in plain                             # the same customers, with the label, when the switch is off


def test_showcase_works_on_the_detail_page_and_in_the_full_record(seeded):
    oid = seeded.store.lookup("opportunity", "harbour-loom")["remote_id"]
    plain = web(seeded).get(f"/o/{oid}").text
    shown = web(seeded, showcase=True).get(f"/o/{oid}").text
    assert "(fictional)" in plain and "(fictional)" not in shown
    assert "Harbour Loom" in shown


def test_showcase_can_be_set_by_the_environment(seeded, monkeypatch):
    monkeypatch.setenv("SBW_SHOWCASE", "1")
    assert "(fictional)" not in web(seeded).get("/").text
    monkeypatch.delenv("SBW_SHOWCASE")
    assert "(fictional)" in web(seeded).get("/").text


def test_serve_takes_a_showcase_flag(ctx, monkeypatch):
    import uvicorn
    from tests.sbw.test_cli_more import run
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(app=app, **kw))
    seed.seed(ctx, "week-of-pipeline")
    run(ctx, "serve", "--port", "8778", "--showcase")
    assert "(fictional)" not in TestClient(seen["app"], base_url="http://127.0.0.1:8778").get("/").text


def alpha(name: str) -> float:
    m = re.search(rf"--{name}:\s*rgba\([^)]*,\s*([\d.]+)\)", CSS)
    assert m, f"--{name} is not a named rgba value"
    return float(m.group(1))


def test_the_glass_is_soft_not_striped():
    assert alpha("glass-flute-hi") <= 0.30 and alpha("glass-flute-lo") <= 0.07     # the flutes are faint
    assert alpha("glass-edge") >= 0.9                                                 # the two edges stay bright
    pane = re.search(r"\.glass-pane\s*{[^}]*}", CSS).group(0)
    assert pane.count("border-left: 2px") == 1 and pane.count("border-right: 2px") == 1
    assert "backdrop-filter" in pane


def test_a_pale_glow_spills_from_the_pane_onto_the_you_side():
    assert re.search(r"--glass-glow:\s*rgba\(", CSS)
    you = re.search(r"\.side-you\s*{[^}]*}", CSS).group(0)
    assert "var(--glass-glow)" in you and "gradient" in you


def test_coral_is_not_shown_for_a_count_of_zero(ctx):
    empty = web(ctx).get("/").text                      # nothing seeded: Action Required is 0
    assert "stat-hot" not in empty and 'review-row hot' not in empty and "lamp-action-required quiet" in empty
    seed.seed(ctx, "week-of-pipeline")
    full = web(ctx).get("/").text                       # two records asked for changes
    assert "stat-hot" in full and 'review-row hot' in full


def test_the_fonts_ship_with_the_package():
    text = (WEB.parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert "static/fonts/*" in text, "a normal install would leave the font files out"
