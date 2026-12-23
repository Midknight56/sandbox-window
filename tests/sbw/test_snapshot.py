import json

import pytest

from pckit import selling
from pckit.config import Settings
from pckit.guard import LiveCatalogRefused
from sandbox_window import context, seed, snapshot
from tests.samples import create_body


def opps(ctx):
    return {o["PartnerOpportunityIdentifier"]: o for o in selling.list_opportunities(ctx.settings, client=ctx.selling)}


def test_save_writes_both_files_and_records_it(ctx, settings):
    seed.seed(ctx, "week-of-pipeline")
    path = snapshot.save(ctx, "one")
    assert path == settings.data_dir / "snapshots" / "one.json" and path.exists()
    assert (settings.data_dir / "snapshots" / "one.public.json").exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["opportunities"]) == 11 and "aws_summaries" in data and "invitations" in data
    assert [s["name"] for s in snapshot.list_snapshots(ctx)] == ["one"]


def test_public_copy_hides_accounts_and_real_emails(ctx, settings):
    seed.seed(ctx, "week-of-pipeline")
    selling.create_opportunity(ctx.settings, {**create_body("Real Co (fictional)"),
                               "Customer": {"Account": {"CompanyName": "Real Co (fictional)", "WebsiteUrl": "https://example.com", "Industry": "Retail",
                                                        "Address": {"CountryCode": "US"}},
                                            "Contacts": [{"FirstName": "A", "LastName": "B", "Email": "jo@corp.io", "BusinessTitle": "C"}]}},
                               client=ctx.selling)
    snapshot.save(ctx, "pub")
    private = (settings.data_dir / "snapshots" / "pub.json").read_text(encoding="utf-8")
    public = (settings.data_dir / "snapshots" / "pub.public.json").read_text(encoding="utf-8")
    assert "jo@corp.io" in private and "jo@corp.io" not in public
    assert ctx.backend.account not in public


def test_snapshot_restore_after_wipe(ctx):
    seed.seed(ctx, "week-of-pipeline")
    before = opps(ctx)
    snapshot.save(ctx, "one")
    ctx.backend.opportunities.clear()
    assert opps(ctx) == {}
    report = snapshot.restore(ctx, "one", dry_run=False)
    assert len(report.created) == 11 and not report.failed
    after = opps(ctx)
    assert set(after) == set(before)
    for ident, rec in before.items():
        assert after[ident]["LifeCycle"]["Stage"] == rec["LifeCycle"]["Stage"], ident
        assert after[ident]["LifeCycle"]["ReviewStatus"] == rec["LifeCycle"]["ReviewStatus"], ident
        assert after[ident]["Customer"]["Account"]["CompanyName"] == rec["Customer"]["Account"]["CompanyName"]


def test_restore_skips_objects_that_still_exist(ctx):
    seed.seed(ctx, "launch-day")
    snapshot.save(ctx, "one")
    report = snapshot.restore(ctx, "one", dry_run=False)
    assert report.created == [] and len(report.skipped) == 3


def test_restore_skips_objects_not_ours(ctx):
    seed.seed(ctx, "launch-day")
    other = create_body("Someone Elses (fictional)")
    other["PartnerOpportunityIdentifier"] = "other-system:1234"
    selling.create_opportunity(ctx.settings, other, client=ctx.selling)
    snapshot.save(ctx, "one")
    ctx.backend.opportunities.clear()
    report = snapshot.restore(ctx, "one", dry_run=False)
    assert len(report.created) == 3 and len(report.not_ours) == 1
    assert "not ours" in report.text()
    assert len(opps(ctx)) == 3


def test_restore_defaults_to_dry_run(ctx):
    seed.seed(ctx, "launch-day")
    snapshot.save(ctx, "one")
    ctx.backend.opportunities.clear()
    report = snapshot.restore(ctx, "one")
    assert report.dry_run and len(report.bodies) == 3 and opps(ctx) == {}
    assert "Nothing was written" in report.text()


def test_restore_unknown_snapshot(ctx):
    with pytest.raises(KeyError):
        snapshot.restore(ctx, "nope")


def test_save_refuses_a_bad_name(ctx):
    with pytest.raises(ValueError):
        snapshot.save(ctx, "../evil")


def test_restore_refuses_the_live_catalog(settings, fake_ok, now):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    with pytest.raises(LiveCatalogRefused):
        snapshot.restore(context.fake_context(live, fake_ok, now=now), "one", dry_run=False)


def test_restore_without_a_solution_reports_the_refusal(make_ctx, fake_ok, now):
    from pckit.fake import FakePartnerCentral
    ctx = make_ctx(fake_ok)
    seed.seed(ctx, "launch-day")
    snapshot.save(ctx, "one")
    empty = make_ctx(FakePartnerCentral(clock=now))          # a Sandbox with no valid solution
    empty.store.add_snapshot("one", ctx.settings.data_dir / "snapshots" / "one.json")
    report = snapshot.restore(empty, "one", dry_run=False)
    assert len(report.created) == 3 and "valid solution" in report.text()


def test_body_from_record_starts_at_prospect_and_moves_a_past_date():
    record = {"PartnerOpportunityIdentifier": "sbw:x:y", "Origin": "Partner Referral", "OpportunityType": "Net New Business",
              "Customer": {}, "Project": {}, "LifeCycle": {"Stage": "Qualified", "TargetCloseDate": "2026-12-01", "NextSteps": "Call."}}
    body = snapshot.body_from_record(record, today="2026-12-22")
    assert body["LifeCycle"] == {"TargetCloseDate": "2027-01-21", "NextSteps": "Call.", "Stage": "Prospect"}
    assert snapshot.body_from_record(record)["LifeCycle"]["TargetCloseDate"] == "2026-12-01"
