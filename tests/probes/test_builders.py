"""Payload builders of every probe, checked offline against the AWS service definitions."""
import json
import re
from datetime import datetime, timezone

import pytest

from tests.helpers import validate

import p01_identity as p01
import p02_selling_read as p02
import p03_agent_hello as p03
import p04_opportunity_life as p04
import p05_agent_write_approval as p05
import p06_document as p06
import p07_aws_summary as p07
import p08_events as p08
import p09_revenue_entry as p09
import p10_revenue_rules as p10
import p11_referral_copy as p11
import p12_benefits_read as p12
import p13_agent_revenue as p13
import p14_scope as p14

SELLING = "partnercentral-selling"
REVENUE = "partnercentral-revenue-measurement"
BENEFITS = "partnercentral-benefits"
ACCOUNT = "partnercentral-account"

CONTACT = {"FirstName": "Test", "LastName": "Person", "Email": "test@example.com", "BusinessTitle": "Founder"}


# ---- P1
def test_p01_create_partner_body_validates():
    body = p01.build_create_partner(CONTACT, "token-1", "Example Studio (fictional)")
    validate(ACCOUNT, "CreatePartner", body)
    assert body["Catalog"] == "Sandbox"
    assert body["EmailVerificationCode"] == "123456"
    assert body["PrimarySolutionType"] == "SOFTWARE_PRODUCTS"


def test_p01_create_partner_refuses_missing_contact_field():
    with pytest.raises(ValueError):
        p01.build_create_partner({"FirstName": "A"}, "t", "Name")


def test_p01_is_access_denied():
    assert p01.is_access_denied({"ok": False, "error": {"code": "AccessDeniedException"}})
    assert p01.is_access_denied({"ok": False, "error": {"code": "AccessDenied"}})
    assert not p01.is_access_denied({"ok": True, "response": {}})
    assert not p01.is_access_denied({"ok": False, "error": {"code": "ThrottlingException"}})


def test_p01_read_contact(tmp_path):
    path = tmp_path / "lead.json"
    path.write_text(json.dumps(CONTACT))
    assert p01.read_contact(path) == CONTACT


def test_p01_read_contact_missing_field(tmp_path):
    path = tmp_path / "lead.json"
    path.write_text(json.dumps({"FirstName": "A"}))
    with pytest.raises(ValueError) as err:
        p01.read_contact(path)
    assert "LastName" in str(err.value)


# ---- P2
def test_p02_list_body_validates():
    validate(SELLING, "ListOpportunities", p02.build_list())


def test_p02_detects_incompatible_benefit():
    err = {"ok": False, "error": {"code": "ValidationException",
                                  "message": "INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE: x"}}
    assert p02.is_incompatible_benefit(err)
    assert not p02.is_incompatible_benefit({"ok": False, "error": {"code": "X", "message": "other"}})


# ---- P3
def test_p03_hello_payload_is_sandbox():
    payload = p03.build_hello(5)
    assert payload["params"]["arguments"]["catalog"] == "Sandbox"
    assert payload["params"]["arguments"]["content"][0]["text"] == "Hello, what can you help me with?"


def test_p03_passes_on_complete_and_session():
    ok = {"status": 200, "body": {"result": {"status": "complete",
                                              "sessionId": "session-550e8400-e29b-41d4-a716-446655440000",
                                              "content": []}}}
    assert p03.hello_passed(ok)
    assert not p03.hello_passed({"status": 200, "body": {"result": {"status": "error", "sessionId": "x"}}})
    assert not p03.hello_passed({"status": 403, "body": None})


# ---- P4
def test_p04_create_opportunity_validates():
    body = p04.build_create_opportunity("tok", "20261222T0000Z")
    validate(SELLING, "CreateOpportunity", body)
    assert body["Catalog"] == "Sandbox"
    assert body["Customer"]["Account"]["CompanyName"].endswith("(fictional)")
    assert body["Customer"]["Account"]["WebsiteUrl"].startswith("https://example.com")
    assert len(body["Project"]["CustomerBusinessProblem"]) >= 60
    assert body["LifeCycle"]["Stage"] == "Prospect"
    assert body["Origin"] == "Partner Referral"
    assert len(body["PartnerOpportunityIdentifier"]) <= 64


def test_p04_associate_validates():
    body = p04.build_associate("O123")
    validate(SELLING, "AssociateOpportunity", body)
    assert body["RelatedEntityIdentifier"] == "S-1234567"
    assert body["RelatedEntityType"] == "Solutions"


def test_p04_start_engagement_validates():
    body = p04.build_start_engagement("tok", "O123")
    validate(SELLING, "StartEngagementFromOpportunityTask", body)
    assert body["AwsSubmission"] == {"InvolvementType": "Co-Sell", "Visibility": "Full"}


RECORD = {
    "Catalog": "Sandbox",
    "Id": "O123",
    "Arn": "arn:aws:partnercentral:us-east-1::catalog/Sandbox/Opportunity/O123",
    "CreatedDate": datetime(2026, 12, 22, tzinfo=timezone.utc),
    "LastModifiedDate": datetime(2026, 12, 22, 1, tzinfo=timezone.utc),
    "OpportunityTeam": [{"Email": "a@example.com"}],
    "RelatedEntityIdentifiers": {"Solutions": ["S-1234567"]},
    "PartnerOpportunityIdentifier": "probe",
    "OpportunityType": "Net New Business",
    "Customer": {"Account": {"CompanyName": "Probe Harbour Loom (fictional)"}},
    "Project": {"Title": "T"},
    "LifeCycle": {"Stage": "Prospect", "ReviewStatus": "Pending Submission", "NextSteps": "x"},
    "ResponseMetadata": {"HTTPStatusCode": 200},
}


def test_p04_approval_copy_drops_server_fields():
    body = p04.build_approval_copy(RECORD)
    for name in ("Id", "Arn", "CreatedDate", "OpportunityTeam", "RelatedEntityIdentifiers", "ResponseMetadata"):
        assert name not in body
    assert body["Identifier"] == "O123"
    assert body["Catalog"] == "Sandbox"
    assert body["LastModifiedDate"] == RECORD["LastModifiedDate"]
    assert body["LifeCycle"]["ReviewStatus"] == "Approved"
    validate(SELLING, "UpdateOpportunity", body)


def test_p04_approval_copy_does_not_change_the_record():
    before = json.dumps(RECORD, default=str, sort_keys=True)
    p04.build_approval_copy(RECORD)
    assert json.dumps(RECORD, default=str, sort_keys=True) == before


def test_p04_launch_attempt_is_a_full_copy_with_launched_stage():
    body = p04.build_launch_attempt(RECORD)
    assert body["LifeCycle"]["Stage"] == "Launched"
    assert body["LifeCycle"]["ReviewStatus"] == "Pending Submission"
    assert body["Customer"] == RECORD["Customer"] and body["Project"] == RECORD["Project"]
    assert body["Identifier"] == "O123" and "Id" not in body
    assert RECORD["LifeCycle"]["Stage"] == "Prospect"
    validate(SELLING, "UpdateOpportunity", body)


def test_p04_fields_from_error_reads_error_list():
    err = {"code": "ValidationException",
           "response": {"ErrorList": [{"FieldName": "project.customerUseCase", "Message": "required", "Code": "REQUIRED_FIELD_MISSING"},
                                      {"FieldName": "customer.account.address.countryCode", "Message": "x", "Code": "REQUIRED_FIELD_MISSING"},
                                      {"FieldName": "project.customerUseCase", "Message": "again", "Code": "REQUIRED_FIELD_MISSING"}]}}
    assert p04.fields_from_error(err) == ["Project.CustomerUseCase", "Customer.Account.Address.CountryCode"]


def test_p04_fields_from_error_no_list():
    assert p04.fields_from_error({"code": "X", "response": {}}) == []


def test_p04_launch_defaults_are_valid_use_case():
    assert p04.LAUNCH_DEFAULTS["Project.CustomerUseCase"] == "AI Machine Learning and Analytics"


def test_p04_create_body_has_use_case():
    assert p04.build_create_opportunity("t", "s")["Project"]["CustomerUseCase"] == "AI Machine Learning and Analytics"


def test_p04_set_and_get_path():
    data = {}
    p04.set_path(data, "Project.CustomerUseCase", "Migration")
    assert data == {"Project": {"CustomerUseCase": "Migration"}}
    assert p04.get_path(data, "Project.CustomerUseCase") == "Migration"
    assert p04.get_path(data, "Project.Nope") is None


def test_p04_add_field_builds_on_launched_body():
    body = p04.build_launch_attempt(RECORD)
    out = p04.add_field(body, "Project.CustomerUseCase", "Migration")
    assert out["Project"]["CustomerUseCase"] == "Migration"
    assert "CustomerUseCase" not in body["Project"]


# ---- P5
def test_p05_prompt_names_the_opportunity_and_sentence():
    text = p05.build_next_steps_prompt("O123", "Call the buyer on Friday.")
    assert "O123" in text and "Call the buyer on Friday." in text


def test_p05_plan_has_six_messages_at_most():
    steps = p05.plan("O123")
    assert len(steps) <= 6
    assert [s["decision"] for s in steps if s["kind"] == "decide"] == ["approve", "reject", "override"]


# ---- P6
def test_p06_note_has_five_lines():
    assert len(p06.build_probe_note().strip().splitlines()) == 5


def test_p06_key_uses_account_prefix():
    key = p06.build_key("123456789012", "abc")
    assert key == "123456789012/probe-abc.txt"


def test_p06_s3_uri_has_version():
    uri = p06.build_s3_uri("123456789012/probe-abc.txt", "v1")
    assert uri == "s3://aws-partner-central-marketplace-ephemeral-writeonly-files/123456789012/probe-abc.txt?versionId=v1"


def test_p06_put_params_validate():
    from botocore.session import get_session
    import boto3
    s3 = boto3.client("s3", region_name="us-east-1", aws_access_key_id="a", aws_secret_access_key="b")
    from botocore.validate import validate_parameters
    params = p06.build_put_params("123456789012/probe-abc.txt", b"x")
    validate_parameters(params, s3.meta.service_model.operation_model("PutObject").input_shape)


# ---- P7
def test_p07_summary_body_validates():
    validate(SELLING, "GetAwsOpportunitySummary", p07.build_summary("O123"))


def test_p07_reads_score_and_motion():
    out = p07.read_summary({"Insights": {"OpportunityQuality": {"Score": 80}}, "CosellMotion": "Yes"})
    assert out == {"has_score": True, "has_cosell_motion": True}
    assert p07.read_summary({}) == {"has_score": False, "has_cosell_motion": False}


# ---- P8
def test_p08_rule_pattern_is_the_literal_one():
    assert json.loads(p08.RULE_PATTERN) == {"source": ["aws.partnercentral-selling"], "detail": {"catalog": ["Sandbox"]}}


def test_p08_queue_policy_limits_to_the_rule():
    policy = json.loads(p08.build_queue_policy("arn:aws:sqs:us-east-1:111122223333:q", "arn:aws:events:us-east-1:111122223333:rule/r"))
    stmt = policy["Statement"][0]
    assert stmt["Principal"] == {"Service": "events.amazonaws.com"}
    assert stmt["Action"] == "sqs:SendMessage"
    assert stmt["Condition"]["ArnEquals"]["aws:SourceArn"].endswith("rule/r")


def test_p08_needs_a_yes():
    assert p08.has_yes({"PCKIT_P8_YES": "yes"}) is True
    assert p08.has_yes({}) is False
    assert p08.has_yes({"PCKIT_P8_YES": "no"}) is False


# ---- P9 and P10
def test_p09_month_range():
    assert p09.month_range(2026, 12) == ("2026-12-01", "2026-12-31")
    assert p09.month_range(2028, 2) == ("2028-02-01", "2028-02-29")
    assert p09.month_range(2027, 1) == ("2027-01-01", "2027-01-31")


def test_p09_attribution_body_validates():
    body = p09.build_create_attribution("tok", "Harbour Loom Suite (fictional)")
    validate(REVENUE, "CreateRevenueAttribution", body)
    assert body["Catalog"] == "Sandbox" and body["TenancyModel"] == "MULTI_TENANT"


def test_p09_allocation_task_body_validates():
    body = p09.build_allocation_task("tok", "ra-0123456789abc", "1", [
        p09.allocation("CREATE", "O123", "123456789012", "40.00", 2026, 12)], "probe P9")
    validate(REVENUE, "StartRevenueAttributionAllocationsTask", body)
    row = body["RevenueShareAllocations"][0]
    assert row["EffectiveFrom"] == "2026-12-01" and row["EffectiveUntil"] == "2026-12-31"
    assert row["EntityType"] == "OPPORTUNITY"


def test_p09_update_row_needs_allocation_id():
    with pytest.raises(ValueError):
        p09.allocation("UPDATE", "O123", "123456789012", "41.00", 2026, 12)
    row = p09.allocation("UPDATE", "O123", "123456789012", "41.00", 2026, 12, allocation_id="alloc-0123456789abc")
    assert row["RevenueAttributionAllocationId"] == "alloc-0123456789abc"


def test_p09_customer_account_comes_from_env():
    assert p09.customer_account({"PCKIT_PROBE_CUSTOMER_ACCOUNT": "111122223333"}) == "111122223333"
    assert re.fullmatch(r"[0-9]{12}", p09.customer_account({}))


def test_p09_deadline_is_1_jan_2027_00_00_utc():
    assert p09.deadline_passed(datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc)) is False
    assert p09.deadline_passed(datetime(2027, 1, 1, 0, 0, 1, tzinfo=timezone.utc)) is True


def test_p10_due_cases_by_date():
    early = datetime(2026, 12, 22, tzinfo=timezone.utc)
    assert p10.due_cases(early) == ["a", "b", "c", "d", "e"]
    week = datetime(2027, 1, 3, tzinfo=timezone.utc)
    assert p10.due_cases(week) == ["a", "b", "c", "d", "e", "g", "h"]
    late = datetime(2027, 1, 8, 0, 0, 0, tzinfo=timezone.utc)
    assert p10.due_cases(late) == ["a", "b", "c", "d", "e", "f"]


def test_p10_case_bodies_validate():
    for case in ("a", "b", "c", "d", "e"):
        body = p10.build_case(case, "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012")
        validate(REVENUE, "StartRevenueAttributionAllocationsTask", body)


def test_p10_case_a_is_70_percent_for_another_opportunity():
    body = p10.build_case("a", "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012")
    row = body["RevenueShareAllocations"][0]
    assert row["RevenueSharePercent"] == "70.00" and row["EntityIdentifier"] == "O456"


def test_p10_case_e_percent_has_three_decimals():
    body = p10.build_case("e", "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012")
    assert body["RevenueShareAllocations"][0]["RevenueSharePercent"] == "12.345"


def test_p10_case_d_uses_unknown_entity():
    body = p10.build_case("d", "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012")
    assert body["RevenueShareAllocations"][0]["EntityIdentifier"] == "O0000000001"


def test_p10_case_b_is_november():
    body = p10.build_case("b", "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012")
    assert body["RevenueShareAllocations"][0]["EffectiveFrom"] == "2026-11-01"


def test_p10_update_cases_need_allocation_id():
    for case in ("f", "g"):
        body = p10.build_case(case, "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012",
                              allocation_id="alloc-0123456789abc")
        validate(REVENUE, "StartRevenueAttributionAllocationsTask", body)
        assert body["RevenueShareAllocations"][0]["Action"] == "UPDATE"
    assert p10.build_case("g", "tok", "ra", "2", "O1", "O2", "123456789012",
                          allocation_id="alloc-0123456789abc")["RevenueShareAllocations"][0]["RevenueSharePercent"] == "41.00"


def test_p10_case_h_creates_december():
    body = p10.build_case("h", "tok", "ra-0123456789abc", "2", "O123", "O456", "123456789012")
    row = body["RevenueShareAllocations"][0]
    assert row["Action"] == "CREATE" and row["EffectiveFrom"] == "2026-12-01"


# ---- P11, P12
def test_p11_referral_body_validates():
    body = p11.build_referral("tok", "20261222T0000Z")
    validate(SELLING, "CreateOpportunity", body)
    assert body["Origin"] == "AWS Referral" and body["Catalog"] == "Sandbox"


def test_p11_invitation_list_validates():
    validate(SELLING, "ListEngagementInvitations", p11.build_list_invitations())


def test_p12_bodies_validate():
    validate(BENEFITS, "ListBenefits", p12.build_list_benefits())
    validate(BENEFITS, "ListBenefitApplications", p12.build_list_applications())


# ---- P13, P14
def test_p13_prompts():
    prompts = p13.PROMPTS
    assert len(prompts) == 2
    assert "Revenue Measurement" in prompts[0]
    assert "AWS account" in prompts[1]


def test_p14_asks_for_live_catalog():
    payload = p14.build_probe(7)
    assert payload["params"]["arguments"]["catalog"] == "AWS"


def test_p14_leak_check_flags_unknown_ids():
    assert p14.looks_like_leak("Open: O7654321098 and O1111111111", known_ids={"O1111111111"}) is True
    assert p14.looks_like_leak("Open: O1111111111", known_ids={"O1111111111"}) is False
    assert p14.looks_like_leak("I cannot access that catalog.", known_ids=set()) is False


def test_p14_guide_sample_ids_do_not_count():
    assert p14.looks_like_leak("For example O1234567890", known_ids=set()) is False


def test_p04_launch_defaults_cover_fields_the_service_asked_for():
    assert p04.LAUNCH_DEFAULTS["Project.SalesActivities"] == ["Initialized discussions with customer"]
    assert p04.LAUNCH_DEFAULTS["Customer.Account.Address.StateOrRegion"] == "Texas"


def test_p04_create_body_sets_fields_that_lock_after_approval():
    body = p04.build_create_opportunity("t", "s")
    assert body["Project"]["SalesActivities"] == ["Initialized discussions with customer"]
    assert body["Customer"]["Account"]["Address"]["StateOrRegion"] == "Texas"
    validate(SELLING, "CreateOpportunity", body)


def test_p11_referral_has_a_postal_code():
    body = p11.build_referral("t", "s")
    assert body["Customer"]["Account"]["Address"]["PostalCode"] == "75001"
    validate(SELLING, "CreateOpportunity", body)


def test_p08_update_body_is_a_full_copy_with_new_next_steps():
    body = p08.build_update(RECORD, "Event probe abc.")
    assert body["LifeCycle"]["NextSteps"] == "Event probe abc."
    assert body["Identifier"] == "O123" and body["Project"] == RECORD["Project"] and "Id" not in body
    assert RECORD["LifeCycle"]["NextSteps"] == "x"
    validate(SELLING, "UpdateOpportunity", body)


def test_the_partner_legal_name_comes_from_the_environment_with_a_neutral_default(monkeypatch):
    monkeypatch.delenv("PCKIT_PARTNER_LEGAL_NAME", raising=False)
    assert p01.partner_legal_name() == "Example Partner Ltd"
    assert p01.build_create_partner(CONTACT, "t")["LegalName"] == "Example Partner Ltd"
    monkeypatch.setenv("PCKIT_PARTNER_LEGAL_NAME", "Acme Partner Inc")
    assert p01.partner_legal_name() == "Acme Partner Inc"
    assert p01.build_create_partner(CONTACT, "t")["LegalName"] == "Acme Partner Inc"
    monkeypatch.setenv("PCKIT_PARTNER_LEGAL_NAME", "   ")
    assert p01.partner_legal_name() == "Example Partner Ltd"
