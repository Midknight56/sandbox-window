"""The try-it folder: built by one command, files only, nothing that needs a network or a server, nothing private."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("tryit") / "try-it"
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "build_try_it.py"), "--out", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    return out


def pages(folder):
    return sorted(folder.glob("*.html"))


def text(folder):
    return {p.name: p.read_text(encoding="utf-8") for p in pages(folder)}


def test_the_folder_has_an_index_16_steps_and_the_app_screens(folder):
    names = {p.name for p in pages(folder)}
    assert "index.html" in names
    assert {f"step-{i:02d}.html" for i in range(1, 17)} <= names
    for page in ("board", "invitations", "benefits", "revenue", "events", "sessions", "seed", "contract", "about"):
        assert f"{page}.html" in names
        assert 'class="home" href="index.html"' in (folder / f"{page}.html").read_text(encoding="utf-8"), f"{page}: the name in the header links to the start"
    assert (folder / "static" / "app.css").is_file() and (folder / "static" / "app.js").is_file()
    assert list((folder / "static" / "fonts").glob("*.woff2"))


def test_every_link_and_file_is_relative_and_exists(folder):
    for name, html in text(folder).items():
        for attr, value in re.findall(r'\b(href|src|action)="([^"]*)"', html):
            assert not re.match(r"(https?:)?//", value), f"{name}: {attr}={value} leaves the folder"
            assert not value.startswith("/"), f"{name}: {attr}={value} is not relative"
            if value.startswith("#") or not value:
                continue
            assert (folder / value.split("#")[0]).is_file(), f"{name}: {attr}={value} points at nothing"
    css = (folder / "static" / "app.css").read_text(encoding="utf-8")
    for value in re.findall(r'url\("([^"]+)"\)', css):
        assert (folder / "static" / value).is_file(), f"app.css: {value}"
        assert not value.startswith("/") and "://" not in value


def test_there_is_no_form_and_no_control_that_needs_a_server(folder):
    for name, html in text(folder).items():
        assert "<form" not in html, f"{name}: a form (needs a server)"
        assert "data-poll" not in html, f"{name}: a button that asks the server"
        assert 'type="submit"' not in html, name


def test_no_private_thing_is_in_any_file(folder):
    bad = [r"C:\\Users", r"C:/Users", r"/Users/", r"\bAKIA[A-Z0-9]{8,}", r"\bASIA[A-Z0-9]{8,}", r"(?i)secret_?access", r"(?i)\bpassword\b\s*[:=]",
           r"(?<![0-9])\d{12}(?![0-9])", r"(?<![0-9])\d{4}[- ]\d{4}[- ]\d{4}(?![0-9])"]
    for p in folder.rglob("*"):
        if p.suffix not in (".html", ".css", ".js", ".json", ".txt"):
            continue
        body = p.read_text(encoding="utf-8")
        for pattern in bad:
            found = re.findall(pattern, body)
            assert not found, f"{p.name}: {pattern} -> {found[:2]}"
        for email in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", body):
            assert email.endswith("@example.com"), f"{p.name}: {email}"


def test_no_full_agent_session_id_is_saved_or_shown(folder):
    pattern = r"session-[0-9a-f]{8}-[0-9a-f]{4}"
    for p in list(folder.rglob("*.html")) + list((ROOT / "docs" / "try-it").rglob("*.json*")):
        assert not re.search(pattern, p.read_text(encoding="utf-8")), p.name


def test_account_numbers_are_shown_masked(folder):
    body = "".join(text(folder).values())
    assert re.search(r"\d{4}••••\d{4}", body), "a masked number looks like 1234••••5678"


def test_the_label_is_left_off_and_the_about_says_what_it_is(folder):
    pages_ = text(folder)
    assert not [n for n, h in pages_.items() if "(fictional)" in h]
    start = pages_["index.html"]
    assert "recorded walk through" in start and "not the live app" in start
    assert "full app" in start and "repository" in start
    assert "invented" in start
    assert "invented" in pages_["about.html"]


def test_every_walk_step_has_a_bar_with_back_next_and_all_steps(folder):
    for i in range(1, 17):
        html = (folder / f"step-{i:02d}.html").read_text(encoding="utf-8")
        assert f"step {i} of 16" in html
        assert 'data-testid="walk-next"' in html and 'data-testid="walk-all"' in html
        assert ('data-testid="walk-back"' in html) == (i > 0)
    last = (folder / "step-16.html").read_text(encoding="utf-8")
    assert re.search(r'href="index.html" data-testid="walk-next">To the start<', last), "the last button goes to the start"


def test_the_refusal_and_the_numbers_come_from_the_recording(folder):
    pages_ = text(folder)
    aws = lambda h: h.split('data-testid="side-aws"')[1]
    assert re.search(r'data-testid="review-status">Action Required<', aws(pages_["step-03.html"]))
    for step in ("step-04.html", "step-05.html"):        # the review really turns Approved, and stays Approved
        assert re.search(r'data-testid="review-status">Approved<', aws(pages_[step])), f"{step}: the AWS side does not say Approved"
    assert 'class="notice bad"' not in pages_["step-04.html"], "step 4 holds an error notice"
    assert "ConflictException" not in "".join(pages_.values()) and "changed after you read it" not in "".join(pages_.values())
    assert not [n for n, h in pages_.items() if re.search(r"<dt>Origin</dt>\s*<dd>\s*</dd>", h)], "an empty Origin label"
    for name in ("step-02.html", "step-07.html", "board.html"):
        assert "They are test records of other runs. In the app, Show everything lists them." in pages_[name], name
    assert "In the app, this page has a button for each of these: seed, save and restore. The walk shows them in steps 6 and 8." in pages_["seed.html"]
    refused = (folder / "step-05.html").read_text(encoding="utf-8")
    assert "is not editable if status is Approved" in refused
    board = (folder / "step-07.html").read_text(encoding="utf-8")
    assert re.search(r'data-testid="stat-approved">12<', board) and re.search(r'data-testid="stat-action-required">1<', board)
    first = (folder / "step-02.html").read_text(encoding="utf-8")
    assert re.search(r'data-testid="stat-approved">11<', first) and re.search(r'data-testid="stat-action-required">2<', first)


def test_the_folder_is_small(folder):
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    assert size < 2_000_000, size


def test_no_page_shows_a_machine_time_in_its_words(folder):
    """A person reads "23 Dec 2026, 08:51:56 UTC", not "2026-12-23T08:51:56.271000+00:00". The command lines and the raw record keep the exact value."""
    for name, html in text(folder).items():
        html = re.sub(r"<pre.*?</pre>|<details.*?</details>|<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
        visible = re.sub(r"<[^>]+>", " ", html)
        assert "+00:00" not in visible and not re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", visible), name
        assert "(polled)" not in visible, name
