import json
import re

import pytest
from fastapi.testclient import TestClient

from pckit.cassette import Cassette
from pckit.fake import FakeAgent
from pckit import selling
from sandbox_window import events, seed, snapshot
from sandbox_window.web.app import create_app

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
PAGES = ["/", "/invitations", "/benefits", "/revenue", "/events", "/sessions", "/seed", "/contract", "/about"]


@pytest.fixture
def seeded(ctx):
    seed.seed(ctx, "week-of-pipeline")
    return ctx


@pytest.fixture
def client(seeded):
    return TestClient(create_app(seeded, port=PORT), base_url=BASE)


def post(client, url, **data):
    return client.post(url, data=data, headers={"Origin": BASE})


def oid(ctx, key):
    return ctx.store.lookup("opportunity", key)["remote_id"]


def test_host_guard_refuses_other_host(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"Host": f"127.0.0.1:{PORT + 1}"}).status_code == 400
    assert client.get("/", headers={"Host": f"localhost:{PORT}"}).status_code == 200
    assert client.get("/").status_code == 200


def test_post_needs_same_origin(client, seeded):
    url = f"/o/{oid(seeded, 'harbour-loom')}/play"
    assert client.post(url, data={"action": "approve"}).status_code == 403
    assert client.post(url, data={"action": "approve"}, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post(url, data={"action": "approve"}, headers={"Origin": BASE}).status_code == 200


@pytest.mark.parametrize("path", PAGES)
def test_every_page_is_split_you_and_aws(client, path):
    r = client.get(path)
    assert r.status_code == 200
    html = r.text
    assert 'data-testid="side-you"' in html and 'data-testid="side-aws"' in html and "glass-pane" in html
    assert "Sandbox Window" in html
    assert not re.search(r'(src|href)="https?://', html)


def test_board_has_a_card_for_each_opportunity(client, seeded):
    html = client.get("/").text
    assert len(re.findall(r'data-testid="card-O\d+"', html)) == 11
    for stage in ("Prospect", "Qualified", "Technical Validation", "Business Validation", "Committed", "Launched", "Closed Lost"):
        assert f'data-testid="stage-{stage.replace(" ", "-")}"' in html
    assert "Harbour Loom (fictional)" in html


def test_board_empty_state(make_ctx, fake_ok):
    c = TestClient(create_app(make_ctx(fake_ok), port=PORT), base_url=BASE)
    html = c.get("/").text
    assert 'data-testid="empty-board"' in html and "No opportunities yet" in html


def test_api_board(client):
    data = client.get("/api/board").json()
    assert sum(len(v) for v in data["stages"].values()) == 11
    assert data["review"]["Action Required"] == 2


def test_api_opportunity(client, seeded):
    data = client.get(f"/api/o/{oid(seeded, 'harbour-loom')}").json()
    assert data["record"]["Id"] == oid(seeded, "harbour-loom") and "summary" in data


def test_api_missing_opportunity(client):
    r = client.get("/api/o/O999")
    assert r.status_code == 404 and "ResourceNotFoundException" in r.json()["error"]


def test_detail_page_shows_record_summary_and_buttons(client, seeded):
    seeded.backend.opportunities[oid(seeded, "harbour-loom")]["Origin"] = ""          # the real API gives no Origin on a read
    html = client.get(f"/o/{oid(seeded, 'harbour-loom')}").text
    for testid in ("play-approve", "play-action-required", "raw-record", "aws-summary", "review-status"):
        assert f'data-testid="{testid}"' in html, testid
    assert "Pending Submission" in html and "score" not in html.lower()
    assert "<dt>Origin</dt><dd></dd>" not in html          # the real API gives no Origin here: no empty label


def test_detail_page_missing_record_shows_the_error(client):
    r = client.get("/o/O999")
    assert r.status_code == 404
    assert 'data-testid="error"' in r.text and "ResourceNotFoundException" in r.text
    assert "play-approve" not in r.text


def test_accounts_are_masked_on_screen(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    seed.seed(c, "launch-day")
    web = TestClient(create_app(c, port=PORT), base_url=BASE)
    html = web.get(f"/o/{oid(c, 'cedar-point-clinics')}").text
    assert "111122223333" not in html and "1111\u2022\u2022\u2022\u20223333" in html
    assert fake_ok.account not in web.get("/").text


def test_play_approve_changes_the_status(client, seeded):
    r = post(client, f"/o/{oid(seeded, 'harbour-loom')}/play", action="approve")
    assert r.status_code == 200 and "Approved" in r.text and 'data-testid="result"' in r.text


def test_play_action_required_needs_comments(client, seeded):
    r = post(client, f"/o/{oid(seeded, 'harbour-loom')}/play", action="action_required", comments="")
    assert r.status_code == 400 and 'data-testid="error"' in r.text
    r = post(client, f"/o/{oid(seeded, 'harbour-loom')}/play", action="action_required", comments="Add a date")
    assert r.status_code == 200 and "Action Required" in r.text and "Add a date" in r.text


def test_play_on_a_missing_record_shows_the_error(client):
    r = post(client, "/o/O999/play", action="approve")
    assert r.status_code == 404 and "ResourceNotFoundException" in r.text


def test_play_unknown_action(client, seeded):
    assert post(client, f"/o/{oid(seeded, 'harbour-loom')}/play", action="reject").status_code == 400


def test_seed_page_lists_fixtures_and_snapshots(client):
    html = client.get("/seed").text
    for name in ("week-of-pipeline", "revenue-month", "launch-day"):
        assert f'data-testid="fixture-{name}"' in html
    assert 'data-testid="snapshot-name"' in html


def test_seed_defaults_to_a_dry_run(client, ctx):
    r = post(client, "/seed/launch-day")
    assert r.status_code == 200 and "Nothing was written" in r.text
    assert ctx.store.lookup("opportunity", "cedar-point-clinics") is None


def test_seed_for_real(client, ctx):
    r = post(client, "/seed/launch-day", dry_run="0")
    assert r.status_code == 200 and "Created 3" in r.text
    assert ctx.store.lookup("opportunity", "cedar-point-clinics")


def test_seed_unknown_fixture(client):
    r = post(client, "/seed/nope")
    assert r.status_code == 404 and "nope" in r.text


def test_snapshot_save_and_restore(client, seeded):
    r = post(client, "/snapshot/save", name="one")
    assert r.status_code == 200 and "one.json" in r.text
    seeded.backend.opportunities.clear()
    r = post(client, "/snapshot/restore", name="one")
    assert "Nothing was written" in r.text and seeded.backend.opportunities == {}
    r = post(client, "/snapshot/restore", name="one", dry_run="0")
    assert "Created 11" in r.text


def test_snapshot_bad_name(client):
    assert post(client, "/snapshot/save", name="../x").status_code == 400


def test_events_page_and_api(client, seeded, now):
    poller = events.Poller(seeded, since=(now() - __import__("datetime").timedelta(minutes=15)).isoformat())
    events.collect(seeded, poller)
    html = client.get("/events").text
    assert html.count('data-testid="event-row"') == 11
    api = client.get("/api/events?since=2000-01-01T00:00:00%2B00:00").json()
    assert len(api["events"]) == 11


def test_events_page_empty_state(make_ctx, fake_ok):
    c = TestClient(create_app(make_ctx(fake_ok), port=PORT), base_url=BASE)
    assert "No changes yet" in c.get("/events").text


def test_invitations_empty_state_is_honest(client):
    assert "No invitations yet" in client.get("/invitations").text


def test_invitations_list(client, seeded):
    seeded.backend.invitations.append({"Id": "engi-0123456789abc", "Status": "PENDING", "EngagementTitle": "Referral from AWS",
                                       "PayloadType": "OpportunityInvitation", "ParticipantType": "RECEIVER"})
    assert "Referral from AWS" in client.get("/invitations").text


def test_benefits_page(client, seeded):
    seeded.backend.benefits.append({"Id": "b1", "Name": "Partner credits", "Status": "Active", "Programs": ["APN"]})
    assert "Partner credits" in client.get("/benefits").text


def test_revenue_page_with_a_month_lock_note(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    seed.seed(c, "revenue-month")
    html = TestClient(create_app(c, port=PORT), base_url=BASE).get("/revenue").text
    assert "Harbour Loom Suite (fictional)" in html and html.count('data-testid="allocation-row"') == 5
    assert "locks" in html.lower() and "2027-01-08" in html


def test_revenue_page_shows_the_refusal_when_no_shares_could_be_made(make_ctx, fake):
    c = make_ctx(fake)
    seed.seed(c, "revenue-month")
    html = TestClient(create_app(c, port=PORT), base_url=BASE).get("/revenue").text
    assert "No shares yet" in html


def test_sessions_list_and_timeline(client, ctx, settings):
    folder = settings.data_dir / "sessions"
    folder.mkdir(parents=True, exist_ok=True)
    cas = Cassette(folder / "demo.jsonl", "record")
    cas.record("mcp", "partnercentral-agents-mcp", "tools/call:sendMessage",
               {"method": "tools/call", "params": {"name": "sendMessage", "arguments": {"content": [{"type": "text", "text": "Hi there"}]}}},
               FakeAgent.complete_result("Hello from the agent"))
    assert 'data-testid="session-demo"' in client.get("/sessions").text
    html = client.get("/sessions/demo").text
    assert "Hi there" in html and "Hello from the agent" in html


def test_sessions_empty_and_unknown(client):
    assert "No recordings yet" in client.get("/sessions").text
    assert client.get("/sessions/nope").status_code == 404
    assert client.get("/sessions/..%2F..%2Fx").status_code in (404, 400)


def test_contract_page_without_and_with_a_run(make_ctx, fake_ok):
    from sandbox_window import contract
    c = make_ctx(fake_ok, agent=FakeAgent([FakeAgent.complete_result("hi")]))
    web = TestClient(create_app(c, port=PORT), base_url=BASE)
    assert "No contract run yet" in web.get("/contract").text
    contract.run(c, only="hello")
    html = web.get("/contract").text
    assert 'data-testid="check-row"' in html and "hello" in html


def test_new_partner_shows_a_waiting_state_not_a_failure(make_ctx, fake_ok, now):
    fake_ok.partner_warmup_seconds = 60
    fake_ok.client("partnercentral-account").create_partner(
        Catalog="Sandbox", ClientToken="a", LegalName="Co", PrimarySolutionType="SOFTWARE_PRODUCTS",
        AllianceLeadContact={"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "C"},
        EmailVerificationCode="123456")
    web = TestClient(create_app(make_ctx(fake_ok), port=PORT), base_url=BASE)
    r = web.get("/")
    assert r.status_code == 200 and 'data-testid="warmup"' in r.text and "getting ready" in r.text.lower()
    assert 'data-refresh="5000"' in r.text


def test_other_service_errors_show_in_words_not_a_crash(make_ctx, fake_ok):
    ctx = make_ctx(fake_ok)

    class Broken:
        def list_opportunities(self, **kw):
            from pckit.fake import client_error
            raise client_error("AccessDeniedException", "The key may not read this.", "ListOpportunities", status=403)

    ctx._selling = Broken()
    r = TestClient(create_app(ctx, port=PORT), base_url=BASE).get("/")
    assert r.status_code == 200 and 'data-testid="error"' in r.text and "The key may not read this." in r.text


def test_static_files_are_served(client):
    assert client.get("/static/app.css").status_code == 200 and client.get("/static/app.js").status_code == 200
    css = client.get("/static/app.css").text
    for name in ("--ground", "--teal", "--teal-deep", "--signal", "--glass-blur"):      # the named values of the look
        assert name + ":" in css
    assert client.get("/static/fonts/nunito-latin-wght-normal.woff2").status_code == 200


# ---- phase 4: empty late stages explain themselves, and an About page
def test_empty_committed_and_launched_columns_say_why(make_ctx, fake):
    c = make_ctx(fake)                               # a Sandbox with no valid solution, like the real one today
    seed.seed(c, "launch-day")                        # the Committed moves are refused, so the columns stay empty
    html = TestClient(create_app(c, port=PORT), base_url=BASE).get("/").text
    for stage in ("Committed", "Launched"):
        assert f'data-testid="why-empty-{stage}"' in html
    assert "AWS asks for a valid solution first." in html
    assert 'data-testid="why-empty-Prospect"' not in html and 'data-testid="why-empty-Closed-Lost"' not in html


def test_no_explanation_when_a_solution_exists(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    html = TestClient(create_app(c, port=PORT), base_url=BASE).get("/").text
    assert "why-empty" not in html and "valid solution" not in html


def test_a_column_with_cards_has_no_explanation(make_ctx, fake_ok):
    c = make_ctx(fake_ok)
    seed.seed(c, "launch-day")                        # Committed works here
    html = TestClient(create_app(c, port=PORT), base_url=BASE).get("/").text
    assert 'data-testid="why-empty-Committed"' not in html


def test_about_page_says_what_it_is_and_what_it_hides(client):
    r = client.get("/about")
    html = r.text
    assert r.status_code == 200 and 'data-testid="nav-about"' in html
    assert 'data-testid="about-what"' in html and 'data-testid="about-catalog"' in html and 'data-testid="about-masking"' in html
    assert "only" in html.lower() and "Sandbox" in html
    assert "1234\u2022\u2022\u2022\u20225678" in html and "12 digit" in html


def test_every_page_links_to_about(client):
    for path in PAGES:
        assert 'href="/about"' in client.get(path).text, path


# ---- phase 5: the board shows the seed set, caps its columns and folds Closed Lost
def other_records(ctx, n, prefix="Other", stage_review="Approved"):
    from tests.samples import create_body
    ids = []
    for i in range(n):
        body = create_body(f"{prefix} {i} (fictional)")
        body["PartnerOpportunityIdentifier"] = f"junk:{prefix}:{i}"
        oid = selling.create_opportunity(ctx.settings, body, client=ctx.selling)["Id"]
        selling.play_aws_review(ctx.settings, oid, stage_review, client=ctx.selling)
        ids.append(oid)
    return ids


def card_ids(html):
    return re.findall(r'data-testid="card-(O\d+)"', html)


def test_the_board_shows_the_seed_set_by_default(ctx):
    seed.seed(ctx, "launch-day")
    other_records(ctx, 4)
    web_ = web_client(ctx)
    html = web_.get("/").text
    assert len(card_ids(html)) == 3 and "4 other records are hidden" in html
    assert 'data-testid="toggle-all"' in html and 'href="/?all=1"' in html


def test_one_control_shows_everything(ctx):
    seed.seed(ctx, "launch-day")
    other_records(ctx, 4)
    html = web_client(ctx).get("/?all=1").text
    assert len(card_ids(html)) == 7 and 'data-testid="hidden-count"' not in html
    assert 'data-testid="toggle-seed"' in html and 'data-testid="toggle-all"' not in html


def test_the_review_counts_follow_what_is_shown(ctx):
    seed.seed(ctx, "launch-day")
    other_records(ctx, 4)
    assert web_client(ctx).get("/api/board").json()["review"]["Approved"] == 3
    assert web_client(ctx).get("/api/board?all=1").json()["review"]["Approved"] == 7


def test_each_column_caps_and_offers_more(ctx):
    other_records(ctx, 10)
    html = web_client(ctx).get("/?all=1").text
    prospect = html.split('data-testid="stage-Prospect"')[1].split('data-testid="stage-')[0]
    assert prospect.count('data-testid="card-') == 10
    assert len(re.findall(r'class="card extra"[^>]*hidden', prospect)) == 4
    assert 'data-testid="more-Prospect"' in prospect and "Show 4 more" in prospect


def test_a_short_column_has_no_more_button(ctx):
    other_records(ctx, 3)
    assert 'data-testid="more-Prospect"' not in web_client(ctx).get("/?all=1").text


def test_closed_lost_is_folded_by_default(ctx):
    from pckit import tidy
    ids = other_records(ctx, 2)
    tidy.close_many(ctx.settings, [{"Id": i} for i in ids], client=ctx.selling)
    html = web_client(ctx).get("/?all=1").text
    assert '<details class="stage folded" data-testid="stage-Closed-Lost">' in html          # no `open`: folded
    block = html.split('data-testid="stage-Closed-Lost"')[1].split("</details>")[0]
    assert block.count('data-testid="card-') == 2 and "Closed Lost <span" in block


def test_the_board_with_no_seed_records_says_so(ctx):
    other_records(ctx, 2)
    html = web_client(ctx).get("/").text
    assert 'data-testid="empty-board"' in html and "2 other records are hidden" in html


def web_client(c):
    return TestClient(create_app(c, port=PORT), base_url=BASE)


def test_times_are_readable_and_the_exact_value_stays_in_the_page(client, ctx):
    ctx.store.add_event({"utc": "2026-12-23T08:51:56.271000+00:00", "detail_type": "Opportunity Updated (polled)", "catalog": "Sandbox", "identifier": "O16579680"})
    html = client.get("/events").text
    visible = re.sub(r"<[^>]+>", " ", html)
    assert "23 Dec 2026, 08:51:56 UTC" in visible and "+00:00" not in visible
    assert "Opportunity updated, found by a check" in visible and "polled" not in visible
    assert 'datetime="2026-12-23T08:51:56.271000+00:00"' in html and 'title="2026-12-23T08:51:56.271000+00:00"' in html
