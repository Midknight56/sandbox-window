import pytest

from pckit import revenue, selling
from pckit.config import Settings
from pckit.guard import LiveCatalogRefused
from sandbox_window import context, fixtures, seed
from sandbox_window.gate import WriteGate


def opps(ctx):
    return list(selling.list_opportunities(ctx.settings, client=ctx.selling))


def test_seed_twice_creates_nothing_new(ctx):
    first = seed.seed(ctx, "week-of-pipeline")
    assert len(first.created) == 12 and not first.failed
    second = seed.seed(ctx, "week-of-pipeline")
    assert second.created == [] and len(second.skipped) == 12      # the AWS referral is not listed, so it is skipped by its reserved identifier
    assert len(opps(ctx)) == 11


def test_seed_recognises_records_after_the_local_store_is_lost(ctx, settings):
    seed.seed(ctx, "week-of-pipeline")
    (settings.data_dir / "sbw.db").unlink()
    ctx2 = context.fake_context(settings, ctx.backend, now=ctx.now)
    again = seed.seed(ctx2, "week-of-pipeline")
    assert again.created == [] and len(again.skipped) == 12 and len(opps(ctx2)) == 11


def test_seed_dry_run_writes_nothing(ctx):
    report = seed.seed(ctx, "week-of-pipeline", dry_run=True)
    assert len(report.bodies) == 12 and report.created == []
    assert opps(ctx) == [] and ctx.store.all("opportunity") == []
    assert "nothing was written" in report.text().lower()


def test_seed_sets_partner_identifier(ctx):
    seed.seed(ctx, "week-of-pipeline")
    ids = {o["PartnerOpportunityIdentifier"] for o in opps(ctx)}
    assert "sbw:week-of-pipeline:harbour-loom" in ids and len(ids) == 11


def test_seed_respects_one_write_a_second(settings, now, fake_ok):
    clock = {"t": 1000.0}
    gate = WriteGate(min_interval=1.0, monotonic=lambda: clock["t"], sleep=lambda s: clock.__setitem__("t", clock["t"] + s))
    ctx = context.fake_context(settings, fake_ok, now=now, gate=gate)
    seed.seed(ctx, "week-of-pipeline")
    times = gate.times
    assert len(times) > 12
    assert all(b - a >= 1.0 - 1e-9 for a, b in zip(times, times[1:]))


def test_seed_full_path_when_a_solution_exists(ctx):
    seed.seed(ctx, "week-of-pipeline")
    by_id = {o["PartnerOpportunityIdentifier"].split(":")[-1]: o for o in opps(ctx)}
    assert by_id["harbour-loom"]["LifeCycle"]["Stage"] == "Prospect"
    assert by_id["harbour-loom"]["LifeCycle"]["ReviewStatus"] == "Pending Submission"
    assert by_id["brightwater-coop"]["LifeCycle"]["Stage"] == "Qualified"
    assert by_id["brightwater-coop"]["LifeCycle"]["ReviewStatus"] == "Approved"
    assert by_id["kestrel-logistics"]["LifeCycle"]["ReviewStatus"] == "Action Required"
    assert by_id["kestrel-logistics"]["LifeCycle"]["ReviewComments"].startswith("Add the pilot")
    # The Sandbox does not let the stage change while AWS asks for changes, so these stay at Prospect.
    assert by_id["kestrel-logistics"]["LifeCycle"]["Stage"] == "Prospect" and by_id["alder-health"]["LifeCycle"]["Stage"] == "Prospect"
    assert by_id["sable-ridge-winery"]["LifeCycle"]["Stage"] == "Committed"
    assert by_id["tidewell-marine"]["LifeCycle"]["Stage"] == "Launched"
    assert by_id["foxglove-education"]["LifeCycle"]["Stage"] == "Closed Lost"
    assert "referral-bluefin" not in by_id                       # made, but the Sandbox never lists it


def test_seed_reports_the_exact_refusal_when_no_solution_exists(make_ctx, fake):
    ctx = make_ctx(fake)
    report = seed.seed(ctx, "launch-day")
    assert len(report.created) == 3 and report.failed == []
    assert len(report.notes) >= 3
    text = report.text()
    assert "is not Valid" in text                      # the refused solution
    assert "valid solution" in text                    # the refused stage
    assert all(o["LifeCycle"]["Stage"] == "Prospect" for o in opps(ctx))


def test_seed_still_makes_what_the_sandbox_allows_without_a_solution(make_ctx, fake):
    ctx = make_ctx(fake)
    report = seed.seed(ctx, "week-of-pipeline")
    assert len(report.created) == 12
    stages = {o["PartnerOpportunityIdentifier"].split(":")[-1]: o["LifeCycle"]["Stage"] for o in opps(ctx)}
    assert stages["brightwater-coop"] == "Qualified" and stages["marrow-street-bakery"] == "Technical Validation"
    assert stages["sable-ridge-winery"] == "Prospect" and stages["tidewell-marine"] == "Prospect"


def test_seed_revenue_month_with_a_solution(ctx):
    report = seed.seed(ctx, "revenue-month")
    assert len(report.created) == 5 and report.attribution["created"] is True
    attribution_id = report.attribution["id"]
    rows = list(revenue.list_allocations(ctx.settings, attribution_id, client=ctx.revenue))
    assert len(rows) == 5 and all(r["Status"] == "ACTIVE" for r in rows)
    again = seed.seed(ctx, "revenue-month")
    assert again.attribution["created"] is False and len(list(revenue.list_allocations(ctx.settings, attribution_id, client=ctx.revenue))) == 5


def test_seed_revenue_month_reports_the_refusal_without_a_solution(make_ctx, fake):
    ctx = make_ctx(fake)
    report = seed.seed(ctx, "revenue-month")
    assert report.attribution["created"] is True
    assert "INVALID_VALUE" in report.text() and "Launched" in report.text()


def test_seed_refuses_the_live_catalog(settings, fake, now):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    with pytest.raises(LiveCatalogRefused):
        seed.seed(context.fake_context(live, fake, now=now), "week-of-pipeline")


def test_seed_unknown_fixture(ctx):
    with pytest.raises(fixtures.FixtureError):
        seed.seed(ctx, "nope")


def test_report_text_is_plain(ctx):
    text = seed.seed(ctx, "launch-day").text()
    assert "Created 3" in text


def test_stage_move_comes_after_submit_and_review(ctx):
    seed.seed(ctx, "week-of-pipeline")
    by_id = {o["PartnerOpportunityIdentifier"].split(":")[-1]: o for o in opps(ctx)}
    assert by_id["marrow-street-bakery"]["LifeCycle"]["Stage"] == "Technical Validation"
    assert by_id["marrow-street-bakery"]["LifeCycle"]["ReviewStatus"] == "Approved"


def test_action_required_items_report_why_the_stage_did_not_move(ctx):
    report = seed.seed(ctx, "week-of-pipeline")
    text = report.text()
    assert "is not editable if status is Action Required" in text


def test_the_aws_referral_is_made_and_reported(ctx):
    report = seed.seed(ctx, "week-of-pipeline")
    assert any(c["key"] == "referral-bluefin" for c in report.created)
    assert ctx.store.lookup("opportunity", "referral-bluefin")
    assert "referral-bluefin" in report.text() and "not listed" in report.text()


def test_past_target_dates_do_not_stop_a_create(make_ctx, fake):
    report = seed.seed(make_ctx(fake), "week-of-pipeline")
    assert not [f for f in report.failed if "future date" in f["text"]]


def test_the_same_refusal_is_shown_once_with_a_count(make_ctx, fake):
    text = seed.seed(make_ctx(fake), "week-of-pipeline").text()
    assert text.count("is not Valid") == 1 and "opportunities)" in text


# ---- a repeat seed brings an existing record up to date (found on the real Sandbox, 22 Dec 2026)
def old_style_record(ctx, key="brightwater-coop", approve=True):
    """A record as an earlier seed left it: at Prospect, no other solution text, approved."""
    from pckit import selling as s
    from sandbox_window import fixtures
    fx = fixtures.load(fixtures.find("week-of-pipeline"), now=ctx.now)
    op = next(o for o in fx.opportunities if o.key == key)
    body = fixtures.to_create_body(op, fx.name)
    body["Project"].pop("OtherSolutionDescription")
    oid = s.create_opportunity(ctx.settings, body, client=ctx.selling)["Id"]
    if approve:
        s.play_aws_review(ctx.settings, oid, "Approved", client=ctx.selling)
    return oid


def test_a_repeat_seed_moves_an_old_record_to_its_stage(make_ctx, fake):
    ctx = make_ctx(fake)                                   # no valid solution, like the real Sandbox
    oid = old_style_record(ctx)
    report = seed.seed(ctx, "week-of-pipeline")
    assert any(u["key"] == "brightwater-coop" and "move to Qualified" in u["steps"] for u in report.updated)
    got = selling.get_opportunity(ctx.settings, oid, client=ctx.selling)
    assert got["LifeCycle"]["Stage"] == "Qualified" and got["Project"]["OtherSolutionDescription"]
    assert "Brought up to date" in report.text()


def test_a_repeat_seed_approves_a_record_left_pending(make_ctx, fake):
    ctx = make_ctx(fake)
    oid = old_style_record(ctx, "marrow-street-bakery", approve=False)
    seed.seed(ctx, "week-of-pipeline")
    got = selling.get_opportunity(ctx.settings, oid, client=ctx.selling)["LifeCycle"]
    assert got["ReviewStatus"] == "Approved" and got["Stage"] == "Technical Validation"


def test_a_complete_record_is_just_skipped(make_ctx, fake):
    ctx = make_ctx(fake)
    seed.seed(ctx, "week-of-pipeline")
    again = seed.seed(ctx, "week-of-pipeline")
    assert again.updated == [] and len(again.skipped) == 12 and again.created == []


def test_a_record_that_aws_asked_to_change_is_left_alone(make_ctx, fake):
    ctx = make_ctx(fake)
    seed.seed(ctx, "week-of-pipeline")
    oid = ctx.store.lookup("opportunity", "kestrel-logistics")["remote_id"]
    again = seed.seed(ctx, "week-of-pipeline")
    assert not any(u["key"] == "kestrel-logistics" for u in again.updated)
    assert selling.get_opportunity(ctx.settings, oid, client=ctx.selling)["LifeCycle"]["ReviewStatus"] == "Action Required"


def test_a_refused_catch_up_is_a_note_not_an_update(make_ctx, fake):
    ctx = make_ctx(fake)
    seed.seed(ctx, "launch-day")                          # Committed is refused (no valid solution)
    again = seed.seed(ctx, "launch-day")
    assert again.updated == [] and any("valid solution" in n["text"] for n in again.notes)
