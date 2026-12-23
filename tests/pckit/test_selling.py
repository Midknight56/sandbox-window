import copy

import pytest
from botocore.exceptions import ClientError

from pckit import selling
from pckit.config import Settings
from pckit.fake import FakePartnerCentral
from pckit.guard import LiveCatalogRefused
from tests.samples import create_body

RECORD = {"Catalog": "Sandbox", "Id": "O1", "Arn": "arn", "CreatedDate": "c", "LastModifiedDate": "m",
          "OpportunityTeam": [{"x": 1}], "RelatedEntityIdentifiers": {"Solutions": []}, "ResponseMetadata": {"a": 1},
          "LifeCycle": {"Stage": "Prospect"}, "Project": {"Title": "T"}}


@pytest.fixture
def fake(now):
    f = FakePartnerCentral(clock=now)
    f.add_solution("S-1000001")
    return f


@pytest.fixture
def client(fake):
    return fake.client("partnercentral-selling")


def test_to_update_body_drops_server_fields():
    body = selling.to_update_body(RECORD)
    for name in ("Id", "Arn", "CreatedDate", "OpportunityTeam", "RelatedEntityIdentifiers", "ResponseMetadata"):
        assert name not in body
    assert body["Identifier"] == "O1" and body["Catalog"] == "Sandbox" and body["LastModifiedDate"] == "m"


def test_to_update_body_does_not_change_the_record():
    before = copy.deepcopy(RECORD)
    selling.to_update_body(RECORD)
    assert RECORD == before


def test_create_adds_catalog_and_token(settings, client):
    made = selling.create_opportunity(settings, create_body(), client=client)
    assert made["Id"].startswith("O")
    got = selling.get_opportunity(settings, made["Id"], client=client)
    assert got["Catalog"] == "Sandbox"


def test_two_creates_get_two_tokens(settings, client):
    a = selling.create_opportunity(settings, create_body("One (fictional)"), client=client)
    b = selling.create_opportunity(settings, create_body("Two (fictional)"), client=client)
    assert a["Id"] != b["Id"]


def test_list_filters_and_pages(settings, client):
    for i in range(3):
        selling.create_opportunity(settings, create_body(f"Co{i} (fictional)"), client=client)
    selling.create_opportunity(settings, create_body("Q (fictional)", stage="Qualified"), client=client)
    assert len(list(selling.list_opportunities(settings, client=client))) == 4
    assert len(list(selling.list_opportunities(settings, stages=["Qualified"], client=client))) == 1
    assert len(list(selling.list_opportunities(settings, company_names=["Co1 (fictional)"], client=client))) == 1


def test_list_uses_max_results_100_and_follows_next_token(settings):
    calls = []

    class C:
        def list_opportunities(self, **kw):
            calls.append(kw)
            return {"OpportunitySummaries": [{"Id": f"O{len(calls)}"}], **({"NextToken": "n"} if len(calls) < 3 else {})}

    out = list(selling.list_opportunities(settings, client=C()))
    assert [o["Id"] for o in out] == ["O1", "O2", "O3"]
    assert all(c["MaxResults"] == 100 for c in calls) and calls[1]["NextToken"] == "n"


def test_list_after_modified_maps_to_the_filter(settings):
    seen = {}

    class C:
        def list_opportunities(self, **kw):
            seen.update(kw)
            return {"OpportunitySummaries": []}

    list(selling.list_opportunities(settings, after_modified="2026-12-22T00:00:00Z", client=C()))
    assert seen["LastModifiedDate"] == {"AfterLastModifiedDate": "2026-12-22T00:00:00Z"}


def test_update_merges_nested_changes(settings, client):
    oid = selling.create_opportunity(settings, create_body(), client=client)["Id"]
    selling.update_opportunity(settings, oid, {"Project": {"Title": "New title"}, "LifeCycle": {"NextSteps": "Ring"}}, client=client)
    got = selling.get_opportunity(settings, oid, client=client)
    assert got["Project"]["Title"] == "New title"
    assert got["Project"]["CustomerBusinessProblem"].startswith("The buyer")
    assert got["LifeCycle"]["NextSteps"] == "Ring" and got["LifeCycle"]["Stage"] == "Prospect"


def test_update_retries_once_when_fields_unchanged(settings, client, fake, now):
    oid = selling.create_opportunity(settings, create_body(), client=client)["Id"]
    fake.before_update = lambda: (now.advance(seconds=3), fake.touch(oid, {"Project": {"Title": "Someone else"}}))
    selling.update_opportunity(settings, oid, {"LifeCycle": {"NextSteps": "Ring"}}, client=client)
    got = selling.get_opportunity(settings, oid, client=client)
    assert got["LifeCycle"]["NextSteps"] == "Ring"
    assert got["Project"]["Title"] == "Someone else"


def test_update_raises_when_field_changed(settings, client, fake, now):
    oid = selling.create_opportunity(settings, create_body(), client=client)["Id"]
    fake.before_update = lambda: (now.advance(seconds=3), fake.touch(oid, {"LifeCycle": {"NextSteps": "Theirs"}}))
    with pytest.raises(ClientError) as e:
        selling.update_opportunity(settings, oid, {"LifeCycle": {"NextSteps": "Mine"}}, client=client)
    assert e.value.response["Error"]["Code"] == "ConflictException"
    assert selling.get_opportunity(settings, oid, client=client)["LifeCycle"]["NextSteps"] == "Theirs"


def test_update_retries_only_once(settings, client, fake, now):
    oid = selling.create_opportunity(settings, create_body(), client=client)["Id"]
    state = {"n": 0}

    def hook():
        state["n"] += 1
        now.advance(seconds=3)
        fake.touch(oid, {"Project": {"Title": f"T{state['n']}"}})

    fake.before_update = hook
    fake.keep_hook = True
    with pytest.raises(ClientError):
        selling.update_opportunity(settings, oid, {"LifeCycle": {"NextSteps": "Mine"}}, client=client)
    assert state["n"] == 2


def test_associate_submit_summary_solutions(settings, client):
    oid = selling.create_opportunity(settings, create_body(), client=client)["Id"]
    selling.associate(settings, oid, "Solutions", "S-1000001", client=client)
    selling.submit_co_sell(settings, oid, client=client)
    # the review status stays Pending Submission after the submit task (live experiment, 22 Dec 2026)
    assert selling.get_opportunity(settings, oid, client=client)["LifeCycle"]["ReviewStatus"] == "Pending Submission"
    assert selling.aws_summary(settings, oid, client=client)["CosellMotion"]
    assert [s["Id"] for s in selling.list_solutions(settings, client=client)] == ["S-1000001"]


def test_play_aws_review_sets_status(settings, client):
    oid = selling.create_opportunity(settings, create_body("A (fictional)"), client=client)["Id"]
    selling.play_aws_review(settings, oid, "Approved", client=client)
    assert selling.get_opportunity(settings, oid, client=client)["LifeCycle"]["ReviewStatus"] == "Approved"
    other = selling.create_opportunity(settings, create_body("B (fictional)"), client=client)["Id"]
    selling.play_aws_review(settings, other, "Action Required", comments="Add a date", client=client)
    life = selling.get_opportunity(settings, other, client=client)["LifeCycle"]
    assert life["ReviewStatus"] == "Action Required" and life["ReviewComments"] == "Add a date"


def test_play_aws_review_refuses_other_status(settings, client):
    oid = selling.create_opportunity(settings, create_body(), client=client)["Id"]
    with pytest.raises(ValueError):
        selling.play_aws_review(settings, oid, "Rejected", client=client)


def test_play_aws_referral_is_made_but_not_readable(settings, client, fake):
    made = selling.play_aws_referral(settings, create_body(), client=client)
    assert made["Id"].startswith("O") and len(fake.referrals) == 1
    assert list(selling.list_opportunities(settings, client=client)) == []


def test_invitations_list_reject_accept(settings, client, fake):
    fake.invitations.append({"Id": "engi-0123456789abc", "Status": "PENDING", "PayloadType": "OpportunityInvitation",
                             "EngagementTitle": "Referral", "ParticipantType": "RECEIVER"})
    fake.invitations.append({"Id": "engi-0123456789abd", "Status": "PENDING", "PayloadType": "OpportunityInvitation",
                             "EngagementTitle": "Other", "ParticipantType": "RECEIVER"})
    assert len(list(selling.list_invitations(settings, client=client))) == 2
    selling.reject_invitation(settings, "engi-0123456789abc", "OPPORTUNITY_NOT_PURSUED", client=client)
    selling.accept_invitation(settings, "engi-0123456789abd", client=client)
    states = {i["Id"]: i["Status"] for i in fake.invitations}
    assert states == {"engi-0123456789abc": "REJECTED", "engi-0123456789abd": "ACCEPTED"}
    assert list(selling.list_invitations(settings, client=client)) == []


@pytest.mark.parametrize("name,args", [
    ("create_opportunity", (create_body(),)),
    ("update_opportunity", ("O1", {})),
    ("associate", ("O1", "Solutions", "S-1")),
    ("submit_co_sell", ("O1",)),
    ("reject_invitation", ("engi-1", "x")),
    ("accept_invitation", ("engi-1",)),
    ("play_aws_review", ("O1", "Approved")),
    ("play_aws_referral", (create_body(),)),
])
def test_writes_refuse_the_live_catalog(settings, name, args):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    with pytest.raises(LiveCatalogRefused):
        getattr(selling, name)(live, *args, client=object())


def test_reads_refuse_the_live_catalog_without_env(settings, monkeypatch):
    monkeypatch.delenv("PCKIT_ALLOW_LIVE_READ", raising=False)
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    with pytest.raises(LiveCatalogRefused):
        selling.get_opportunity(live, "O1", client=object())
    with pytest.raises(LiveCatalogRefused):
        list(selling.list_opportunities(live, client=object()))
