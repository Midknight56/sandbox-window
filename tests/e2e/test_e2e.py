"""End to end tests in a headless browser at three sizes: laptop, desktop and phone."""
import re

import pytest

from tests.e2e.conftest import measure

PAGES = ["/", "/invitations", "/benefits", "/revenue", "/events", "/sessions", "/sessions/demo", "/seed", "/contract", "/about"]


def go(v, path):
    response = v["page"].goto(v["base"] + path)
    v["page"].wait_for_load_state("networkidle")
    return response


def fresh_opportunity(v):
    """A new opportunity at Pending Submission, so a test never depends on what an earlier test did."""
    import uuid
    from pckit import selling
    from tests.samples import create_body
    body = create_body(f"Fresh {uuid.uuid4().hex[:6]} (fictional)")
    body["PartnerOpportunityIdentifier"] = f"sbw:e2e:{uuid.uuid4().hex[:10]}"
    return selling.create_opportunity(v["ctx"].settings, body, client=v["ctx"].selling)["Id"]


def opportunity_id(v, key):
    return v["ctx"].store.lookup("opportunity", key)["remote_id"]


def test_e2e_board_shows_seeded_pipeline(view):
    page = view["page"]
    go(view, "/")
    assert page.get_by_test_id("side-you").is_visible() and page.get_by_test_id("side-aws").is_visible()
    assert page.locator('[data-testid^="card-"]').count() == 16            # 11 listed in the pipeline + 5 launched in the revenue fixture
    assert page.get_by_test_id("review-Action-Required").inner_text().strip().endswith("2")
    assert page.get_by_test_id("catalog").inner_text() == "Sandbox"
    assert measure(page) == []


@pytest.mark.parametrize("path", PAGES)
def test_e2e_every_page_fits_and_has_no_console_error(view, path):
    page = view["page"]
    response = go(view, path)
    assert response.status == 200
    assert page.get_by_test_id("side-you").is_visible()
    assert page.locator(".glass-pane").count() == 1
    assert measure(page) == [], (view["name"], path)


def test_e2e_detail_page_fits(view):
    page = view["page"]
    go(view, "/o/" + opportunity_id(view, "harbour-loom"))
    assert page.get_by_test_id("play-approve").is_visible()
    assert measure(page) == []


def test_e2e_play_approve_changes_card(view):
    page = view["page"]
    oid = fresh_opportunity(view)
    go(view, "/o/" + oid)
    assert page.get_by_test_id("review-status").inner_text() == "Pending Submission"
    page.get_by_test_id("play-approve").click()
    assert page.get_by_test_id("confirm").is_visible()
    page.get_by_test_id("confirm-yes").click()
    page.wait_for_load_state("networkidle")
    assert page.get_by_test_id("result").is_visible()
    assert page.get_by_test_id("review-status").inner_text() == "Approved"
    go(view, "/?all=1")                     # a record made by the test is not in the seed set
    assert "Approved" in page.get_by_test_id(f"card-{oid}").inner_text()


def test_e2e_cancel_leaves_the_card_alone(view):
    page = view["page"]
    oid = fresh_opportunity(view)
    go(view, "/o/" + oid)
    before = page.get_by_test_id("review-status").inner_text()
    page.get_by_test_id("play-approve").click()
    page.get_by_test_id("confirm-no").click()
    assert not page.get_by_test_id("confirm").is_visible()
    assert page.get_by_test_id("review-status").inner_text() == before


def test_e2e_action_required_without_comments_shows_an_error(view):
    view["allowed"].append(r"status of 400")
    page = view["page"]
    go(view, "/o/" + opportunity_id(view, "harbour-loom"))
    page.get_by_test_id("play-action-required").click()
    page.get_by_test_id("confirm-yes").click()
    page.wait_for_load_state("networkidle")
    assert "Comments cannot be empty" in page.get_by_test_id("error").inner_text()


def test_e2e_play_on_missing_record_shows_error(view):
    view["allowed"].append(r"status of 404")
    page = view["page"]
    response = go(view, "/o/O999")
    assert response.status == 404
    assert "ResourceNotFoundException" in page.get_by_test_id("error").inner_text()
    assert page.get_by_test_id("play-approve").count() == 0
    assert measure(page) == []


def test_e2e_phone_board_fits(view):
    if view["name"] != "phone":
        pytest.skip("phone only")
    page = view["page"]
    go(view, "/")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    cards = page.locator('[data-testid^="card-"]')
    for i in range(cards.count()):
        box = cards.nth(i).bounding_box()
        assert box["x"] >= 16 - 0.5 and box["x"] + box["width"] <= 390 - 16 + 0.5
    assert measure(page) == []


def test_e2e_seed_preview_shows_the_report(view):
    page = view["page"]
    go(view, "/seed")
    page.get_by_test_id("preview-launch-day").click()
    page.wait_for_load_state("networkidle")
    assert "Nothing was written" in page.get_by_test_id("report").inner_text()
    assert measure(page) == []


def test_e2e_events_check_now(view):
    page = view["page"]
    go(view, "/events")
    page.get_by_test_id("check-now").click()
    page.wait_for_function("document.querySelector('[data-testid=\"events-status\"]').textContent.length > 0")
    assert re.search(r"new|Nothing new", page.get_by_test_id("events-status").inner_text())
    assert measure(page) == []


def test_e2e_session_page_shows_both_sides(view):
    page = view["page"]
    go(view, "/sessions/demo")
    assert "Hi there" in page.get_by_test_id("you-item").first.inner_text()
    assert "update_opportunity_enhanced" in page.get_by_test_id("aws-item").first.inner_text()


def test_e2e_the_board_shows_the_seed_set_and_one_control_shows_everything(view):
    page = view["page"]
    go(view, "/")
    assert page.locator('[data-testid^="card-"]').count() == 16
    assert "other records are hidden" in page.get_by_test_id("hidden-count").inner_text()
    page.get_by_test_id("toggle-all").click()
    page.wait_for_load_state("networkidle")
    assert page.locator('[data-testid^="card-"]').count() >= 25      # the tests above add their own records
    assert measure(page) == []
    page.get_by_test_id("toggle-seed").click()
    page.wait_for_load_state("networkidle")
    assert page.locator('[data-testid^="card-"]').count() == 16


def test_e2e_a_long_column_caps_and_opens_with_show_more(view):
    page = view["page"]
    go(view, "/?all=1")
    column = page.get_by_test_id("stage-Prospect")
    visible = lambda: column.locator('a.card:visible').count()
    assert visible() == 6
    page.get_by_test_id("more-Prospect").click()
    assert visible() > 6 and not page.get_by_test_id("more-Prospect").is_visible()
    assert measure(page) == []


def test_e2e_closed_lost_is_folded_until_opened(view):
    page = view["page"]
    go(view, "/?all=1")
    folded = page.get_by_test_id("stage-Closed-Lost")
    assert folded.locator("a.card:visible").count() == 0
    folded.locator("summary").click()
    assert folded.locator("a.card:visible").count() >= 2
    assert measure(page) == []


def test_e2e_the_default_board_is_short_at_desktop_width(view):
    if view["name"] != "desktop":
        pytest.skip("desktop only")
    page = view["page"]
    go(view, "/")
    assert page.evaluate("document.documentElement.scrollHeight") <= 1.6 * 1080
