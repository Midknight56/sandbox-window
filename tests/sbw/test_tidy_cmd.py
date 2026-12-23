import io
import json

import pytest

from pckit import selling
from pckit.config import Settings
from pckit.guard import LiveCatalogRefused
from sandbox_window import cli, context, seed, snapshot
from sandbox_window import tidy as sbw_tidy
from sandbox_window.gate import WriteGate
from tests.samples import create_body


def run(ctx, *argv):
    out = io.StringIO()
    code = cli.main(list(argv), ctx=ctx, out=out)
    return code, out.getvalue()


def junk(ctx, name, status=None, comments=None):
    body = create_body(f"{name} (fictional)")
    body["PartnerOpportunityIdentifier"] = f"junk:{name}"
    oid = selling.create_opportunity(ctx.settings, body, client=ctx.selling)["Id"]
    if status:
        selling.play_aws_review(ctx.settings, oid, status, comments, client=ctx.selling)
    return oid


def stage(ctx, oid):
    return selling.get_opportunity(ctx.settings, oid, client=ctx.selling)["LifeCycle"]["Stage"]


@pytest.fixture
def messy(ctx):
    seed.seed(ctx, "launch-day")
    return [junk(ctx, "One"), junk(ctx, "Two", "Approved"), junk(ctx, "Three", "Action Required", "Add a date")]


def test_the_default_is_a_dry_run(ctx, messy):
    code, text = run(ctx, "tidy")
    assert code == 0 and "3 records are not in the seed set" in text
    assert "Nothing was changed. Add --yes to close 3 records." in text
    assert all(stage(ctx, o) == "Prospect" for o in messy)


def test_the_dry_run_lists_each_record(ctx, messy):
    text = run(ctx, "tidy")[1]
    for oid in messy:
        assert oid in text
    assert "One (fictional)" in text and "Action Required" in text


def test_yes_closes_the_leftovers_and_never_the_seed_set(ctx, messy):
    code, text = run(ctx, "tidy", "--yes")
    assert code == 0 and "Closed 3" in text
    assert all(stage(ctx, o) == "Closed Lost" for o in messy)
    mine = [r for r in selling.list_opportunities(ctx.settings, client=ctx.selling)
            if r["PartnerOpportunityIdentifier"].startswith("sbw:launch-day:")]
    assert len(mine) == 3 and all(r["LifeCycle"]["Stage"] == "Committed" for r in mine)


def test_a_second_run_has_nothing_to_do(ctx, messy):
    run(ctx, "tidy", "--yes")
    code, text = run(ctx, "tidy", "--yes")
    assert code == 0 and "Nothing to tidy" in text


def test_one_write_a_second(settings, fake_ok, now):
    clock = {"t": 500.0}
    gate = WriteGate(min_interval=1.0, monotonic=lambda: clock["t"], sleep=lambda s: clock.__setitem__("t", clock["t"] + s))
    c = context.fake_context(settings, fake_ok, now=now, gate=gate)
    junk(c, "A")
    junk(c, "B", "Approved")
    gate.times.clear()
    run(c, "tidy", "--yes")
    assert len(gate.times) == 3                                   # A: approve and close, B: close
    assert all(b - a >= 1.0 - 1e-9 for a, b in zip(gate.times, gate.times[1:]))


def test_a_kept_snapshot_protects_its_records(ctx, messy):
    snapshot.save(ctx, "keep-me")
    junk(ctx, "Later")
    code, text = run(ctx, "tidy", "--keep-snapshot", "keep-me")
    assert "1 record is not in the seed set" in text and "Later" in text and "One (fictional)" not in text
    run(ctx, "tidy", "--keep-snapshot", "keep-me", "--yes")
    assert all(stage(ctx, o) == "Prospect" for o in messy)


def test_snapshots_protect_nothing_unless_named(ctx, messy):
    snapshot.save(ctx, "everything")
    assert "3 records are not in the seed set" in run(ctx, "tidy")[1]


def test_unknown_snapshot(ctx):
    code, text = run(ctx, "tidy", "--keep-snapshot", "nope")
    assert code != 0 and "nope" in text


def test_the_reason_can_be_chosen(ctx, messy):
    run(ctx, "tidy", "--yes", "--reason", "Price")
    got = selling.get_opportunity(ctx.settings, messy[0], client=ctx.selling)["LifeCycle"]
    assert got["ClosedLostReason"] == "Price"
    assert run(ctx, "tidy", "--reason", "Because")[0] != 0


def test_an_error_on_one_record_is_shown_and_the_rest_go_on(ctx, messy, monkeypatch):
    real = selling.update_opportunity

    def flaky(settings, identifier, changes, client=None):
        if identifier == messy[0]:
            from pckit.fake import client_error
            raise client_error("ValidationException", "Account 444455556666 refuses this.", "UpdateOpportunity")
        return real(settings, identifier, changes, client=client)

    monkeypatch.setattr(selling, "update_opportunity", flaky)
    code, text = run(ctx, "tidy", "--yes")
    assert code == 1 and "Closed 2" in text and "Failed 1" in text
    assert "444455556666" not in text and "4444" in text
    assert stage(ctx, messy[1]) == "Closed Lost" and stage(ctx, messy[2]) == "Closed Lost"


def test_output_is_masked(ctx):
    body = create_body("Numbers (fictional)")
    body["PartnerOpportunityIdentifier"] = "junk:444455556666"
    selling.create_opportunity(ctx.settings, body, client=ctx.selling)
    text = run(ctx, "tidy")[1]
    assert "444455556666" not in text and "junk:" in text


def test_only_the_sandbox_catalog(settings, fake_ok, now):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    c = context.fake_context(live, fake_ok, now=now)
    with pytest.raises(LiveCatalogRefused):
        sbw_tidy.run(c, yes=True)


def test_the_seed_set_is_every_shipped_fixture(ctx):
    ids = sbw_tidy.seed_identifiers(ctx)
    assert "sbw:week-of-pipeline:harbour-loom" in ids and "sbw:launch-day:cedar-point-clinics" in ids
    assert "sbw:revenue-month:rm-amber-dental" in ids
