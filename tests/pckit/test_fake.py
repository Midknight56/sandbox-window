import uuid
from datetime import datetime, timezone

import pytest
from botocore.exceptions import ClientError

from pckit import agent_reply
from pckit.fake import FakeAgent, FakePartnerCentral
from tests.samples import create_body, launched, new_attribution, row, start


def code(exc):
    return exc.value.response["Error"]["Code"]


def error_codes(task):
    return [e["ErrorCode"] for e in task.get("ErrorDetailList", [])]


@pytest.fixture
def fake(now):
    f = FakePartnerCentral(clock=now)
    f.add_solution("S-1000001")
    return f


@pytest.fixture
def sel(fake):
    return fake.client("partnercentral-selling")


def test_create_get_roundtrip(sel):
    made = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())
    got = sel.get_opportunity(Catalog="Sandbox", Identifier=made["Id"])
    assert got["Id"] == made["Id"] and got["LifeCycle"]["ReviewStatus"] == "Pending Submission"
    assert got["Customer"]["Account"]["CompanyName"] == "Acme Loom (fictional)"


def test_create_is_idempotent_on_client_token(sel):
    a = sel.create_opportunity(Catalog="Sandbox", ClientToken="same", **create_body())
    b = sel.create_opportunity(Catalog="Sandbox", ClientToken="same", **create_body())
    assert a["Id"] == b["Id"]


def test_get_unknown_is_not_found(sel):
    with pytest.raises(ClientError) as e:
        sel.get_opportunity(Catalog="Sandbox", Identifier="O1")
    assert code(e) == "ResourceNotFoundException"


def test_aws_catalog_is_denied(sel):
    with pytest.raises(ClientError) as e:
        sel.list_opportunities(Catalog="AWS")
    assert code(e) == "AccessDeniedException"


def test_update_with_old_modified_date_conflicts(sel, now):
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    rec = sel.get_opportunity(Catalog="Sandbox", Identifier=oid)
    now.advance(seconds=5)
    sel.update_opportunity(Catalog="Sandbox", Identifier=oid, LastModifiedDate=rec["LastModifiedDate"],
                           LifeCycle={**rec["LifeCycle"], "NextSteps": "first"})
    with pytest.raises(ClientError) as e:
        sel.update_opportunity(Catalog="Sandbox", Identifier=oid, LastModifiedDate=rec["LastModifiedDate"],
                               LifeCycle={**rec["LifeCycle"], "NextSteps": "second"})
    assert code(e) == "ConflictException"


def test_launch_needs_a_valid_solution(sel):
    from pckit.selling import to_update_body
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    body = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
    body["LifeCycle"]["Stage"] = "Launched"
    with pytest.raises(ClientError) as e:
        sel.update_opportunity(**body)
    fields = [x["FieldName"] for x in e.value.response["ErrorList"]]
    assert "relatedEntityIdentifiers.solutions" in fields


def test_associate_refuses_an_unknown_solution(sel):
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    with pytest.raises(ClientError) as e:
        sel.associate_opportunity(Catalog="Sandbox", OpportunityIdentifier=oid, RelatedEntityType="Solutions",
                                  RelatedEntityIdentifier="S-1234567")
    assert "is not Valid" in e.value.response["Error"]["Message"]


def test_launch_needs_use_case_and_sales_activities(sel):
    from pckit.selling import to_update_body
    body = create_body()
    del body["Project"]["CustomerUseCase"]
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **body)["Id"]
    sel.associate_opportunity(Catalog="Sandbox", OpportunityIdentifier=oid, RelatedEntityType="Solutions",
                              RelatedEntityIdentifier="S-1000001")
    upd = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
    upd["LifeCycle"]["Stage"] = "Launched"
    with pytest.raises(ClientError) as e:
        sel.update_opportunity(**upd)
    assert "project.customerUseCase" in [x["FieldName"] for x in e.value.response["ErrorList"]]


def test_launch_works_when_everything_is_there(fake, sel):
    oid = launched(fake)
    assert sel.get_opportunity(Catalog="Sandbox", Identifier=oid)["LifeCycle"]["Stage"] == "Launched"


def test_fields_lock_after_approval(sel, now):
    from pckit.selling import to_update_body
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    body = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
    body["LifeCycle"]["ReviewStatus"] = "Approved"
    sel.update_opportunity(**body)
    body = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
    body["Customer"]["Account"]["CompanyName"] = "Other (fictional)"
    with pytest.raises(ClientError) as e:
        sel.update_opportunity(**body)
    assert "not editable if status is Approved" in e.value.response["Error"]["Message"]
    body = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
    body["LifeCycle"]["NextSteps"] = "changed"
    sel.update_opportunity(**body)


def test_list_filters(fake, sel):
    sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body("Alpha (fictional)"))
    sel.create_opportunity(Catalog="Sandbox", ClientToken="b", **create_body("Beta (fictional)", stage="Qualified"))
    names = lambda r: sorted(x["Customer"]["Account"]["CompanyName"] for x in r["OpportunitySummaries"])
    assert len(sel.list_opportunities(Catalog="Sandbox")["OpportunitySummaries"]) == 2
    assert names(sel.list_opportunities(Catalog="Sandbox", LifeCycleStage=["Qualified"])) == ["Beta (fictional)"]
    assert names(sel.list_opportunities(Catalog="Sandbox", LifeCycleReviewStatus=["Approved"])) == []
    assert names(sel.list_opportunities(Catalog="Sandbox", CustomerCompanyName=["Alpha (fictional)"])) == ["Alpha (fictional)"]


def test_list_after_modified_date(fake, sel, now):
    sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body("Alpha (fictional)"))
    now.advance(minutes=10)
    cut = now()
    now.advance(minutes=1)
    sel.create_opportunity(Catalog="Sandbox", ClientToken="b", **create_body("Beta (fictional)"))
    out = sel.list_opportunities(Catalog="Sandbox", LastModifiedDate={"AfterLastModifiedDate": cut})
    assert [x["Customer"]["Account"]["CompanyName"] for x in out["OpportunitySummaries"]] == ["Beta (fictional)"]


def test_list_pages(sel):
    for i in range(5):
        sel.create_opportunity(Catalog="Sandbox", ClientToken=str(i), **create_body(f"Co{i} (fictional)"))
    first = sel.list_opportunities(Catalog="Sandbox", MaxResults=2)
    assert len(first["OpportunitySummaries"]) == 2 and first["NextToken"]
    second = sel.list_opportunities(Catalog="Sandbox", MaxResults=2, NextToken=first["NextToken"])
    third = sel.list_opportunities(Catalog="Sandbox", MaxResults=2, NextToken=second["NextToken"])
    assert len(third["OpportunitySummaries"]) == 1 and "NextToken" not in third


# ---- revenue rules
def test_fake_cap_rule(fake):
    attribution = new_attribution(fake)
    a, b = launched(fake, "A (fictional)"), launched(fake, "B (fictional)")
    assert start(fake, attribution, [row(a, "40.00")])["Status"] == "COMPLETE"
    task = start(fake, attribution, [row(b, "70.00")])
    assert task["Status"] == "FAILED" and error_codes(task) == ["ALLOCATION_CAP_EXCEEDED"]
    assert start(fake, attribution, [row(b, "60.00")])["Status"] == "COMPLETE"


def test_fake_lock_edge(fake, now):
    attribution = new_attribution(fake)
    a = launched(fake)
    created = start(fake, attribution, [row(a, "40.00", 2026, 12)])
    assert created["Status"] == "COMPLETE"
    rev = fake.client("partnercentral-revenue-measurement")
    alloc = rev.list_revenue_attribution_allocations(Catalog="Sandbox", RevenueAttributionIdentifier=attribution)
    alloc_id = alloc["RevenueAttributionAllocationSummaries"][0]["RevenueAttributionAllocationId"]
    now.t = datetime(2027, 1, 7, 23, 59, 59, tzinfo=timezone.utc)
    ok = start(fake, attribution, [row(a, "41.00", 2026, 12, "UPDATE", allocation_id=alloc_id)])
    assert ok["Status"] == "COMPLETE"
    now.t = datetime(2027, 1, 8, 0, 0, 0, tzinfo=timezone.utc)
    closed = start(fake, attribution, [row(a, "42.00", 2026, 12, "UPDATE", allocation_id=alloc_id)])
    assert closed["Status"] == "FAILED" and error_codes(closed) == ["IMMUTABLE_ALLOCATION"]


def test_fake_older_month_is_locked(fake):
    attribution = new_attribution(fake)
    task = start(fake, attribution, [row(launched(fake), "10.00", 2026, 11)])
    assert error_codes(task) == ["IMMUTABLE_ALLOCATION"]


def test_fake_revision_rule(fake):
    attribution = new_attribution(fake)
    a = launched(fake)
    assert start(fake, attribution, [row(a, "10.00")], revision="1")["Status"] == "COMPLETE"
    rev = fake.client("partnercentral-revenue-measurement")
    assert rev.get_revenue_attribution(Catalog="Sandbox", Identifier=attribution)["Revision"] == "2"
    with pytest.raises(ClientError) as e:
        start(fake, attribution, [row(a, "10.00", 2027, 1)], revision="1")
    assert code(e) == "ConflictException"


def test_fake_failed_task_keeps_the_revision(fake):
    attribution = new_attribution(fake)
    start(fake, attribution, [row("O0000000001")])
    rev = fake.client("partnercentral-revenue-measurement")
    assert rev.get_revenue_attribution(Catalog="Sandbox", Identifier=attribution)["Revision"] == "1"


def test_fake_unknown_entity(fake):
    task = start(fake, new_attribution(fake), [row("O0000000001")])
    assert error_codes(task) == ["RESOURCE_NOT_FOUND"]


def test_fake_entity_must_be_launched(fake, sel):
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    task = start(fake, new_attribution(fake), [row(oid)])
    assert error_codes(task) == ["INVALID_VALUE"]
    assert "Launched" in task["ErrorDetailList"][0]["ErrorMessage"]


def test_fake_percent_pattern_is_refused_at_start(fake):
    with pytest.raises(ClientError) as e:
        start(fake, new_attribution(fake), [row(launched(fake), "12.345")])
    assert code(e) == "ValidationException"


def test_fake_task_can_stay_in_progress(fake):
    fake.task_polls_before_done = 2
    attribution = new_attribution(fake)
    a = launched(fake)
    rev = fake.client("partnercentral-revenue-measurement")
    first = start(fake, attribution, [row(a)])
    assert first["Status"] == "IN_PROGRESS"
    assert rev.get_revenue_attribution_allocations_task(Catalog="Sandbox", RevenueAttributionIdentifier=attribution)["Status"] == "IN_PROGRESS"
    assert rev.get_revenue_attribution_allocations_task(Catalog="Sandbox", RevenueAttributionIdentifier=attribution)["Status"] == "COMPLETE"


def test_fake_list_allocations_filters_and_pages(fake):
    attribution = new_attribution(fake)
    a = launched(fake)
    start(fake, attribution, [row(a, "10.00", 2026, 12)])
    start(fake, attribution, [row(a, "10.00", 2027, 1)])
    rev = fake.client("partnercentral-revenue-measurement")
    both = rev.list_revenue_attribution_allocations(Catalog="Sandbox", RevenueAttributionIdentifier=attribution)
    assert len(both["RevenueAttributionAllocationSummaries"]) == 2
    jan = rev.list_revenue_attribution_allocations(Catalog="Sandbox", RevenueAttributionIdentifier=attribution,
                                                   AfterEffectiveFrom="2026-12-15")
    assert [r["EffectiveFrom"] for r in jan["RevenueAttributionAllocationSummaries"]] == ["2027-01-01"]


# ---- partner, agent, other
def test_partner_create_and_aws_denied(fake):
    acct = fake.client("partnercentral-account")
    assert acct.list_partners(Catalog="Sandbox")["PartnerSummaryList"] == []
    acct.create_partner(Catalog="Sandbox", ClientToken="a", LegalName="Co", PrimarySolutionType="SOFTWARE_PRODUCTS",
                        AllianceLeadContact={"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "C"},
                        EmailVerificationCode="123456")
    assert len(acct.list_partners(Catalog="Sandbox")["PartnerSummaryList"]) == 1
    with pytest.raises(ClientError) as e:
        acct.list_partners(Catalog="AWS")
    assert code(e) == "AccessDeniedException"


def test_new_partner_delay(fake, now):
    """source: probe P2. Right after a partner is made the selling read is refused for a short time."""
    fake.partner_warmup_seconds = 30
    acct = fake.client("partnercentral-account")
    acct.create_partner(Catalog="Sandbox", ClientToken="a", LegalName="Co", PrimarySolutionType="SOFTWARE_PRODUCTS",
                        AllianceLeadContact={"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "C"},
                        EmailVerificationCode="123456")
    sel = fake.client("partnercentral-selling")
    with pytest.raises(ClientError) as e:
        sel.list_opportunities(Catalog="Sandbox")
    assert e.value.response["Reason"] == "INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE"
    now.advance(seconds=31)
    sel.list_opportunities(Catalog="Sandbox")


def test_s3_put_returns_a_version(fake):
    out = fake.client("s3").put_object(Bucket="b", Key="k", Body=b"x")
    assert out["VersionId"]
    assert fake.client("sts").get_caller_identity()["Account"] == fake.account


def test_agent_both_key_styles_parse():
    for style in ("camel", "snake", "real"):
        agent = FakeAgent([FakeAgent.approval_result(style, "t1")])
        turn = agent.send_message([{"type": "text", "text": "go"}])
        assert turn.status == "requires_approval"
        assert [a.tool_use_id for a in turn.approvals] == ["t1"], style


def test_agent_plays_turns_in_order_and_records_calls():
    agent = FakeAgent([FakeAgent.complete_result("one"), FakeAgent.complete_result("two")])
    assert agent.send_message([{"type": "text", "text": "a"}]).text == "one"
    assert agent.send_message([{"type": "text", "text": "b"}], session_id="s").text == "two"
    assert [c["session_id"] for c in agent.calls] == [None, "s"]
    with pytest.raises(AssertionError):
        agent.send_message([{"type": "text", "text": "c"}])


# ---- rules found by live runs on 22 Dec 2026 (source: live smoke and experiments)
def test_create_needs_a_future_target_close_date(sel):
    body = create_body()
    body["LifeCycle"]["TargetCloseDate"] = "2026-12-01"
    with pytest.raises(ClientError) as e:
        sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **body)
    assert "Target Close Date should be a future date" in e.value.response["Error"]["Message"]


def test_create_needs_a_unique_identifier(sel):
    sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())
    with pytest.raises(ClientError) as e:
        sel.create_opportunity(Catalog="Sandbox", ClientToken="b", **create_body())
    assert 'unique value for the "Partner CRM Unique Identifier"' in e.value.response["Error"]["Message"]


def test_an_aws_referral_is_made_but_cannot_be_read_back(sel):
    body = create_body()
    body["Origin"] = "AWS Referral"
    made = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **body)
    assert made["Id"].startswith("O")
    assert sel.list_opportunities(Catalog="Sandbox")["OpportunitySummaries"] == []
    for call in (lambda: sel.get_opportunity(Catalog="Sandbox", Identifier=made["Id"]),
                 lambda: sel.associate_opportunity(Catalog="Sandbox", OpportunityIdentifier=made["Id"],
                                                   RelatedEntityType="Solutions", RelatedEntityIdentifier="S-1000001")):
        with pytest.raises(ClientError) as e:
            call()
        assert code(e) == "ResourceNotFoundException"
    with pytest.raises(ClientError) as e:
        sel.create_opportunity(Catalog="Sandbox", ClientToken="b", **body)
    assert "unique value" in e.value.response["Error"]["Message"]


def full_update(sel, oid, **life):
    from pckit.selling import to_update_body
    body = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
    body["LifeCycle"].update(life)
    return sel.update_opportunity(**body)


def test_submit_leaves_the_status_alone(sel):
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    sel.start_engagement_from_opportunity_task(Catalog="Sandbox", ClientToken="t", Identifier=oid,
                                               AwsSubmission={"InvolvementType": "Co-Sell", "Visibility": "Full"})
    assert sel.get_opportunity(Catalog="Sandbox", Identifier=oid)["LifeCycle"]["ReviewStatus"] == "Pending Submission"


def test_stage_cannot_change_while_pending_submission(sel):
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    with pytest.raises(ClientError) as e:
        full_update(sel, oid, Stage="Qualified")
    assert "You can not update the stage when Opportunity status is Pending Submission" in e.value.response["Error"]["Message"]


def test_stage_up_to_business_validation_needs_a_solution_or_a_description(sel):
    plain = create_body()
    plain["Project"].pop("OtherSolutionDescription", None)
    a = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **plain)["Id"]
    full_update(sel, a, ReviewStatus="Approved")
    with pytest.raises(ClientError) as e:
        full_update(sel, a, Stage="Qualified")
    assert "Associate atleast one solution OR include the OtherSolutionDescription" in e.value.response["Error"]["Message"]
    other = create_body("Other Co (fictional)")
    other["PartnerOpportunityIdentifier"] = "x:2"
    other["Project"]["OtherSolutionDescription"] = "A hosted tool."
    b = sel.create_opportunity(Catalog="Sandbox", ClientToken="b", **other)["Id"]
    full_update(sel, b, ReviewStatus="Approved")
    for stage in ("Qualified", "Technical Validation", "Business Validation"):
        full_update(sel, b, Stage=stage)
    with pytest.raises(ClientError) as e:
        full_update(sel, b, Stage="Committed")
    assert "valid solution" in e.value.response["Error"]["Message"]


def test_stage_is_locked_while_action_required(fake, sel):
    body = create_body()
    body["Project"]["OtherSolutionDescription"] = "A hosted tool."
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **body)["Id"]
    full_update(sel, oid, ReviewStatus="Action Required", ReviewComments="Add a date")
    with pytest.raises(ClientError) as e:
        full_update(sel, oid, Stage="Qualified")
    assert "lifeCycle.stage is not editable if status is Action Required" in e.value.response["Error"]["Message"]


def test_review_status_cannot_change_once_approved(sel):
    oid = sel.create_opportunity(Catalog="Sandbox", ClientToken="a", **create_body())["Id"]
    full_update(sel, oid, ReviewStatus="Approved")
    with pytest.raises(ClientError) as e:
        full_update(sel, oid, ReviewStatus="Action Required", ReviewComments="x")
    assert "lifeCycle.reviewStatus is not editable if status is Approved" in e.value.response["Error"]["Message"]
