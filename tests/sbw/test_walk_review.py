"""The fixes after a blind reader went through the recorded walk (25 Dec 2026): seed page, session time, dates, benefits fold,
event links, invitations that can be told apart. Each test failed before its fix."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sandbox_window import seed
from sandbox_window.web.app import create_app

ROOT = Path(__file__).resolve().parents[2]
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def client(ctx):
    seed.seed(ctx, "week-of-pipeline")
    return TestClient(create_app(ctx, port=PORT), base_url=BASE)


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("walk-review") / "try-it"
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "build_try_it.py"), "--out", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    return out


def page(folder, name):
    return (folder / name).read_text(encoding="utf-8")


def plain(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


# ---- 3. the time of a recording, in the app
def test_a_recording_shows_when_it_was_made_on_its_page_and_in_the_list(client, settings):
    folder = settings.data_dir / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "docs" / "try-it" / "sessions" / "morning-run.jsonl", folder / "morning-run.jsonl")
    assert "22 Dec 2026, 06:00:36 UTC" in plain(client.get("/sessions").text)
    one = client.get("/sessions/morning-run").text
    assert "Recorded 22 Dec 2026, 06:00:36 UTC" in plain(one)
    assert 'datetime="2026-12-22T06:00:36.886500+00:00"' in one      # the exact value stays in the page


# ---- 5. benefits: the first 8, the rest in the fold the board has
def test_benefits_show_the_first_eight_and_fold_the_rest(client, ctx):
    ctx.backend.benefits.extend({"Id": f"ben-{i:02d}", "Name": f"Benefit {i:02d}", "Status": "ACTIVE", "Programs": ["APN"]} for i in range(12))
    html = client.get("/benefits").text
    rows = re.findall(r'<li class="row[^"]*"[^>]*data-testid="benefit-row"[^>]*>', html)
    assert len(rows) == 12
    assert len([r for r in rows if " hidden" in r]) == 4 and len([r for r in rows if "extra" in r]) == 4
    assert "Show 4 more" in html and 'data-more' in html


def test_eight_or_fewer_benefits_have_no_fold(client, ctx):
    ctx.backend.benefits.extend({"Id": f"ben-{i:02d}", "Name": f"Benefit {i:02d}", "Status": "ACTIVE", "Programs": ["APN"]} for i in range(8))
    html = client.get("/benefits").text
    assert "data-more" not in html and "hidden" not in re.findall(r'<li class="row[^"]*"[^>]*data-testid="benefit-row"[^>]*>', html)[0]


# ---- 6. an event id that has a page links to its deal
def test_an_event_id_with_a_page_is_a_link_and_one_without_stays_text(client, ctx):
    for when, ident in (("2026-12-23T00:35:42.653000+00:00", "O16579677"), ("2026-12-23T00:36:00.000000+00:00", "ra-0000016579418")):
        ctx.store.add_event({"utc": when, "detail_type": "Opportunity Updated (polled)", "catalog": "Sandbox", "identifier": ident})
    html = client.get("/events").text
    assert '<a href="/o/O16579677"' in html
    assert "/o/ra-0000016579418" not in html and "ra-0000016579418" in html


# ---- 7. invitations that share a name can be told apart
def test_two_invitations_with_one_name_can_be_told_apart(client, ctx):
    for ident, sent in (("engi-jdzklkktlfb2y", "2026-12-22T05:39:41.489314+00:00"), ("engi-b5lm7kbsd52oz", "2026-12-22T06:12:09.100000+00:00")):
        ctx.backend.invitations.append({"Id": ident, "Status": "PENDING", "EngagementTitle": "Proof approval flow", "InvitationDate": sent,
                                        "PayloadType": "OpportunityInvitation", "ParticipantType": "RECEIVER"})
    html = client.get("/invitations").text
    rows = [plain(r) for r in re.findall(r'<li class="row" data-testid="invitation-row">(.*?)</li>', html, re.S)]
    assert len(rows) == 2 and rows[0] != rows[1]
    assert "22 Dec 2026, 05:39:41 UTC" in rows[0] and "22 Dec 2026, 06:12:09 UTC" in rows[1]
    assert "lfb2y" in rows[0] and "sd52oz" in rows[1]


def test_an_invitation_with_no_date_still_shows_the_end_of_its_id(client, ctx):
    ctx.backend.invitations.append({"Id": "engi-0123456789abc", "Status": "PENDING", "EngagementTitle": "Referral from AWS",
                                    "PayloadType": "OpportunityInvitation", "ParticipantType": "RECEIVER"})
    assert "89abc" in plain(client.get("/invitations").text)


# ---- 1. the seed page of the walk
def test_the_walk_seed_page_shows_the_run_and_the_snapshot(folder):
    html = page(folder, "seed.html")
    text = plain(html)
    assert "Nothing run yet" not in text and "No snapshots yet" not in text
    assert "Created 0. Skipped 11" in text                       # the counts of step 6
    assert 'href="step-06.html"' in html and 'href="step-08.html"' in html
    assert re.search(r'class="mono">film<', html), "the snapshot film is listed"
    assert text.count("In the app, this page has a button for each of these") == 1
    assert html.index("In the app, this page has a button") < html.index('data-testid="fixtures"')   # once, at the top


# ---- 2. the banner names the button and jumps to it
@pytest.mark.parametrize("step, label, target", [("step-03.html", "Approve", "play-approve"), ("step-04.html", "Ask for changes", "play-action-required")])
def test_the_banner_names_the_button_as_a_link_that_jumps_to_it(folder, step, label, target):
    html = page(folder, step)
    banner = re.search(r'data-testid="walk-text">(.*?)</span>', html, re.S).group(1)
    link = re.search(r'<a class="walk-jump" href="#([\w-]+)">([^<]+)</a>', banner)
    assert link and link.group(2) == label
    assert f'id="{link.group(1)}"' in html and f'data-testid="{target}"' in html


# ---- 3. step 16
def test_step_16_says_when_the_session_was_recorded_and_why_the_board_differs(folder):
    text = plain(page(folder, "step-16.html"))
    assert "Recorded 22 Dec 2026, 06:00:36 UTC" in text
    assert "one Qualified deal" in text and "Kestrel Logistics" in text and "step 6" in text
    assert "23 Dec 2026, 00:35:42 UTC" in text


# ---- 4. the days of the run
def test_the_walk_names_both_days_of_the_run(folder):
    text = plain(page(folder, "index.html"))
    assert "22 and 23 Dec 2026 (UTC)" in text
    assert not re.search(r"run on the AWS Sandbox catalog on 22 Dec 2026", text)


# ---- 5, 6, 7 in the walk
def test_the_walk_benefits_page_is_folded(folder):
    html = page(folder, "benefits.html")
    total = len(re.findall(r'data-testid="benefit-row"', html))
    shown = len([r for r in re.findall(r'<li class="row[^"]*"[^>]*data-testid="benefit-row"[^>]*>', html) if " hidden" not in r])
    assert total > 8 and shown == 8
    assert f"Show {total - 8} more" in html


def test_the_walk_events_link_only_to_pages_that_exist(folder):
    html = page(folder, "events.html")
    cells = re.findall(r'<td class="mono">(.*?)</td>', html, re.S)
    links = [re.search(r'href="([^"]+)"', c).group(1) for c in cells if "<a " in c]
    plain_cells = [plain(c) for c in cells if "<a " not in c]
    assert links and plain_cells
    for target in links:
        assert (folder / target).is_file(), target


def test_the_walk_invitations_can_be_told_apart(folder):
    rows = [plain(r) for r in re.findall(r'<li class="row" data-testid="invitation-row">(.*?)</li>', page(folder, "invitations.html"), re.S)]
    assert len(rows) >= 2 and len(set(rows)) == len(rows)


# ---- titles of their own, a Back link on About (second round, 25 Dec 2026)
APP_TITLES = {"/": "Board, Sandbox Window", "/invitations": "Invitations, Sandbox Window", "/benefits": "Benefits, Sandbox Window",
              "/revenue": "Revenue, Sandbox Window", "/events": "Events, Sandbox Window", "/sessions": "Sessions, Sandbox Window",
              "/seed": "Seed, Sandbox Window", "/contract": "Contract, Sandbox Window", "/about": "About, Sandbox Window"}


def title_of(html):
    return re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()


@pytest.mark.parametrize("path, expected", sorted(APP_TITLES.items()))
def test_every_app_page_has_a_title_of_its_own(client, path, expected):
    assert title_of(client.get(path).text) == expected


def test_an_opportunity_and_a_recording_have_titles_of_their_own(client, ctx, settings):
    any_id = ctx.store.lookup("opportunity", "harbour-loom")["remote_id"]
    assert title_of(client.get(f"/o/{any_id}").text) == f"Opportunity {any_id}, Sandbox Window"
    folder = settings.data_dir / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "docs" / "try-it" / "sessions" / "morning-run.jsonl", folder / "morning-run.jsonl")
    assert title_of(client.get("/sessions/morning-run").text) == "Recording morning-run, Sandbox Window"


def test_no_two_pages_of_the_walk_share_a_title(folder):
    titles = {}
    for p in sorted(folder.glob("*.html")):
        titles.setdefault(title_of(p.read_text(encoding="utf-8")), []).append(p.name)
    clashes = {t: n for t, n in titles.items() if len(n) > 1}
    assert not clashes, clashes
    assert title_of(page(folder, "step-03.html")) == "Step 3 of 16, Sandbox Window"
    assert title_of(page(folder, "index.html")) == "A recorded walk through, Sandbox Window"
    assert title_of(page(folder, "events.html")) == "Events, Sandbox Window"


def test_the_about_page_of_the_walk_has_a_back_link_and_the_script_that_serves_it(folder):
    html = page(folder, "about.html")
    assert re.search(r'<a class="btn" href="index.html" data-back data-testid="back">Back</a>', html)
    assert "[data-back]" in (folder / "static" / "app.js").read_text(encoding="utf-8")
