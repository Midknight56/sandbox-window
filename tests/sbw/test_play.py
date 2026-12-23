import pytest
from botocore.exceptions import ClientError

from pckit import selling
from pckit.config import Settings
from pckit.guard import LiveCatalogRefused
from sandbox_window import context, play, seed


def first_id(ctx, key):
    return ctx.store.lookup("opportunity", key)["remote_id"]


def test_approve_changes_the_card(ctx):
    seed.seed(ctx, "week-of-pipeline")
    oid = first_id(ctx, "harbour-loom")
    out = play.approve(ctx, oid)
    assert out["before"] == "Pending Submission" and out["after"] == "Approved"
    assert selling.get_opportunity(ctx.settings, oid, client=ctx.selling)["LifeCycle"]["ReviewStatus"] == "Approved"


def test_action_required_with_comments(ctx):
    seed.seed(ctx, "week-of-pipeline")
    oid = first_id(ctx, "harbour-loom")
    out = play.action_required(ctx, oid, "Add a date")
    assert out["before"] == "Pending Submission" and out["after"] == "Action Required"
    assert selling.get_opportunity(ctx.settings, oid, client=ctx.selling)["LifeCycle"]["ReviewComments"] == "Add a date"


def test_action_required_needs_comments(ctx):
    with pytest.raises(ValueError):
        play.action_required(ctx, "O1", "")


def test_play_on_a_missing_record_raises_not_found(ctx):
    with pytest.raises(ClientError) as e:
        play.approve(ctx, "O999")
    assert e.value.response["Error"]["Code"] == "ResourceNotFoundException"


def test_play_refuses_other_catalog(settings, fake_ok, now):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    c = context.fake_context(live, fake_ok, now=now)
    with pytest.raises(LiveCatalogRefused):
        play.approve(c, "O1")
    with pytest.raises(LiveCatalogRefused):
        play.referral(c, "week-of-pipeline", "referral-bluefin")


def test_referral_is_made_but_the_sandbox_will_not_return_it(ctx):
    out = play.referral(ctx, "week-of-pipeline", "harbour-loom")
    assert out["origin"] == "AWS Referral" and out["readable"] is False and out["id"].startswith("O")
    assert ctx.backend.referrals[0]["PartnerOpportunityIdentifier"].startswith("sbw:referral:")


def test_referral_unknown_key(ctx):
    with pytest.raises(KeyError):
        play.referral(ctx, "week-of-pipeline", "nope")
