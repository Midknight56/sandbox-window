import botocore.session
import pytest

from sandbox_window import fixtures
from tests.helpers import validate

NAMES = ["week-of-pipeline", "revenue-month", "launch-day"]


def model():
    return botocore.session.get_session().get_service_model("partnercentral-selling")


def write(tmp_path, **override):
    op = {"key": "k", "company": "Acme (fictional)", "website": "https://example.com/acme", "industry": "Retail",
          "country": "US", "title": "T", "problem": "A real problem that is long enough to pass the check.",
          "delivery_models": ["SaaS or PaaS"], "monthly_spend_usd": 100, "stage": "Prospect", "target_close": "+30d",
          "next_steps": "Call by {date:+3d}.", "primary_need": "Co-Sell - Technical Consultation",
          "opportunity_type": "Net New Business",
          "contacts": [{"first_name": "A", "last_name": "B", "email": "a@example.com", "title": "C"}], "submit": False}
    op.update(override)
    import yaml
    path = tmp_path / "f.yaml"
    path.write_text(yaml.safe_dump({"name": "f", "partner_solution": "S-1234567", "opportunities": [op]}), encoding="utf-8")
    return path


@pytest.mark.parametrize("name", NAMES)
def test_fixture_enums_match_service_model(name, now):
    fx = fixtures.load(fixtures.find(name), now=now)
    m = model()
    enum = lambda shape: set(m.shape_for(shape).enum)
    assert fx.opportunities
    for op in fx.opportunities:
        assert op.industry in enum("Industry") and op.stage in enum("Stage") and op.primary_need in enum("PrimaryNeedFromAws")
        assert set(op.delivery_models) <= enum("DeliveryModel") and op.opportunity_type in enum("OpportunityType")
        assert op.origin in enum("OpportunityOrigin") and op.country in enum("CountryCode")
        if op.closed_lost_reason:
            assert op.closed_lost_reason in enum("ClosedLostReason")


def test_bad_enum_is_refused_with_the_field_name(tmp_path, now):
    with pytest.raises(fixtures.FixtureError) as e:
        fixtures.load(write(tmp_path, industry="Bogus"), now=now)
    assert "industry" in str(e.value) and "Bogus" in str(e.value)


@pytest.mark.parametrize("name", NAMES)
def test_every_create_body_is_valid_for_the_service(name, now):
    fx = fixtures.load(fixtures.find(name), now=now)
    for op in fx.opportunities:
        body = fixtures.to_create_body(op, fx.name)
        validate("partnercentral-selling", "CreateOpportunity", {"Catalog": "Sandbox", "ClientToken": "t", **body})


def test_fixture_relative_dates(tmp_path, now):
    fx = fixtures.load(write(tmp_path, target_close="+45d"), now=now)
    op = fx.opportunities[0]
    assert op.target_close == "2027-02-05"            # 22 Dec 2026 plus 45 days
    assert op.next_steps == "Call by 2026-12-25."


def test_relative_date_in_the_past(tmp_path, now):
    assert fixtures.load(write(tmp_path, target_close="-5d"), now=now).opportunities[0].target_close == "2026-12-17"


def test_fixture_refuses_real_email(tmp_path, now):
    with pytest.raises(fixtures.FixtureError) as e:
        fixtures.load(write(tmp_path, contacts=[{"first_name": "A", "last_name": "B", "email": "a@corp.io", "title": "C"}]), now=now)
    assert "example.com" in str(e.value)


def test_fixture_needs_fictional_suffix(tmp_path, now):
    with pytest.raises(fixtures.FixtureError) as e:
        fixtures.load(write(tmp_path, company="Acme"), now=now)
    assert "(fictional)" in str(e.value)


def test_fixture_website_must_be_example_com(tmp_path, now):
    with pytest.raises(fixtures.FixtureError):
        fixtures.load(write(tmp_path, website="https://acme.io/"), now=now)


def test_fixture_identifier_length(tmp_path, now):
    with pytest.raises(fixtures.FixtureError) as e:
        fixtures.load(write(tmp_path, key="k" * 60), now=now)
    assert "64" in str(e.value)


def test_fixture_problem_length(tmp_path, now):
    with pytest.raises(fixtures.FixtureError):
        fixtures.load(write(tmp_path, problem="too short"), now=now)
    with pytest.raises(fixtures.FixtureError):
        fixtures.load(write(tmp_path, problem="x" * 2001), now=now)


def test_next_steps_limit_after_dates(tmp_path, now):
    with pytest.raises(fixtures.FixtureError):
        fixtures.load(write(tmp_path, next_steps="x" * 256), now=now)


def test_review_needs_submit(tmp_path, now):
    with pytest.raises(fixtures.FixtureError):
        fixtures.load(write(tmp_path, aws_review="Approved", submit=False), now=now)


def test_duplicate_keys_refused(tmp_path, now):
    import yaml
    path = write(tmp_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["opportunities"].append(dict(data["opportunities"][0]))
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(fixtures.FixtureError):
        fixtures.load(path, now=now)


def test_create_body_shape(now):
    fx = fixtures.load(fixtures.find("week-of-pipeline"), now=now)
    body = fixtures.to_create_body(fx.opportunities[0], fx.name)
    assert body["PartnerOpportunityIdentifier"] == "sbw:week-of-pipeline:harbour-loom"
    assert body["Customer"]["Account"]["CompanyName"] == "Harbour Loom (fictional)"
    assert body["Project"]["ExpectedCustomerSpend"][0]["Amount"] == "4000.00"
    assert body["LifeCycle"]["Stage"] == "Prospect"
    assert body["Customer"]["Account"]["Address"]["StateOrRegion"] == "Texas"
    assert body["Customer"]["Contacts"][0]["Email"] == "mara.quill@example.com"


def test_create_body_starts_late_stages_at_prospect(now):
    fx = fixtures.load(fixtures.find("launch-day"), now=now)
    assert all(fixtures.to_create_body(o, fx.name)["LifeCycle"]["Stage"] == "Prospect" for o in fx.opportunities)


def test_week_of_pipeline_content(now):
    fx = fixtures.load(fixtures.find("week-of-pipeline"), now=now)
    ops = fx.opportunities
    assert len(ops) == 12
    assert {o.stage for o in ops} == {"Prospect", "Qualified", "Technical Validation", "Business Validation",
                                       "Committed", "Launched", "Closed Lost"}
    assert sum(o.aws_review == "Action Required" for o in ops) == 2
    assert sum(o.origin == "AWS Referral" for o in ops) == 1


def test_revenue_month_content(now):
    fx = fixtures.load(fixtures.find("revenue-month"), now=now)
    assert fx.attribution["name"].endswith("(fictional)") and len(fx.opportunities) == 5
    assert all(o.stage == "Launched" and o.customer_aws_account for o in fx.opportunities)
    assert sum(float(o.revenue_share_percent) for o in fx.opportunities) == 100.0


def test_launch_day_content(now):
    fx = fixtures.load(fixtures.find("launch-day"), now=now)
    assert len(fx.opportunities) == 3
    assert all(o.stage == "Committed" and o.aws_review == "Approved" for o in fx.opportunities)


def test_available_lists_the_three():
    assert set(fixtures.available()) >= set(NAMES)


def test_find_unknown_fixture():
    with pytest.raises(fixtures.FixtureError):
        fixtures.find("nope")


# ---- facts from the live Sandbox (22 Dec 2026)
def test_create_body_names_an_other_solution(now):
    fx = fixtures.load(fixtures.find("week-of-pipeline"), now=now)
    body = fixtures.to_create_body(fx.opportunities[0], fx.name)
    assert body["Project"]["OtherSolutionDescription"]


def test_create_date_is_always_in_the_future(now):
    fx = fixtures.load(fixtures.find("week-of-pipeline"), now=now)
    today = now().date().isoformat()
    for op in fx.opportunities:
        assert fixtures.to_create_body(op, fx.name)["LifeCycle"]["TargetCloseDate"] > today, op.key
    launched = next(o for o in fx.opportunities if o.key == "tidewell-marine")
    assert launched.target_close < today                       # the fixture keeps its own date for the later step
    assert fixtures.to_create_body(launched, fx.name)["LifeCycle"]["TargetCloseDate"] == "2027-01-21"


def test_every_stage_move_has_a_submit(now):
    for name in ("week-of-pipeline", "launch-day", "revenue-month"):
        for op in fixtures.load(fixtures.find(name), now=now).opportunities:
            if op.stage != "Prospect":
                assert op.submit, (name, op.key)


def test_every_opportunity_is_created_at_prospect(now):
    """The stage can change only after the review status is set (live), so every create starts at Prospect."""
    for name in ("week-of-pipeline", "launch-day", "revenue-month"):
        fx = fixtures.load(fixtures.find(name), now=now)
        assert all(fixtures.to_create_body(o, fx.name)["LifeCycle"]["Stage"] == "Prospect" for o in fx.opportunities)
