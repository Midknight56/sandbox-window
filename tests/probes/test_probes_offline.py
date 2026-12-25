"""Checks that need no AWS: every probe is safe to start with no key, enums are real, writes stay in the Sandbox."""
import importlib
import inspect
import re
from pathlib import Path

import boto3
import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
PROBES = ["p01_identity", "p02_selling_read", "p03_agent_hello", "p04_opportunity_life",
          "p05_agent_write_approval", "p06_document", "p07_aws_summary", "p08_events",
          "p09_revenue_entry", "p10_revenue_rules", "p11_referral_copy", "p12_benefits_read",
          "p13_agent_revenue", "p14_scope"]


def model(service):
    return boto3.client(service, region_name="us-east-1", aws_access_key_id="a",
                        aws_secret_access_key="b").meta.service_model


@pytest.mark.parametrize("name", PROBES)
def test_probe_stops_cleanly_without_a_key_file(name, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PCKIT_KEY_FILE", str(tmp_path / "missing.json"))
    monkeypatch.setenv("PCKIT_P8_YES", "yes")

    def no_network(*a, **k):
        raise AssertionError("A probe called the network with no key file")

    monkeypatch.setattr(httpx, "post", no_network)
    module = importlib.import_module(name)
    kwargs = {"argv": []} if "argv" in inspect.signature(module.main).parameters else {}
    assert module.main(**kwargs) == 2
    assert "key" in capsys.readouterr().out.lower()


def test_a_probe_with_no_key_named_in_the_environment_says_what_to_set(tmp_path, monkeypatch, capsys):
    """No fixed key path: a home folder that holds a key file is ignored."""
    home = tmp_path / "home"
    (home / ".keys").mkdir(parents=True)
    (home / ".keys" / "some-key.json").write_text("{}")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("PCKIT_KEY_FILE", raising=False)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    module = importlib.import_module("p02_selling_read")
    assert module.main() == 2
    out = capsys.readouterr().out
    assert "PCKIT_KEY_FILE" in out
    assert not hasattr(importlib.import_module("_common"), "DEFAULT_KEY_FILE")


@pytest.mark.parametrize("name", PROBES)
def test_probe_has_a_docstring_and_main(name):
    module = importlib.import_module(name)
    assert module.__doc__ and callable(module.main)


def test_enums_used_in_probe_bodies_exist_in_the_service_models():
    import p01_identity as p01
    import p04_opportunity_life as p04
    import p09_revenue_entry as p09
    import p11_referral_copy as p11
    sell, acct, rev = model("partnercentral-selling"), model("partnercentral-account"), model("partnercentral-revenue-measurement")

    def enum(m, shape):
        return set(m.shape_for(shape).enum)

    body = p04.build_create_opportunity("t", "s")
    assert body["Customer"]["Account"]["Industry"] in enum(sell, "Industry")
    assert set(body["PrimaryNeedsFromAws"]) <= enum(sell, "PrimaryNeedFromAws")
    assert set(body["Project"]["DeliveryModels"]) <= enum(sell, "DeliveryModel")
    assert body["OpportunityType"] in enum(sell, "OpportunityType")
    assert body["Origin"] in enum(sell, "OpportunityOrigin")
    assert body["LifeCycle"]["Stage"] in enum(sell, "Stage")
    assert body["Project"]["ExpectedCustomerSpend"][0]["CurrencyCode"] in enum(sell, "CurrencyCode")
    assert body["Project"]["ExpectedCustomerSpend"][0]["Frequency"] in enum(sell, "PaymentFrequency")
    assert body["Customer"]["Account"]["Address"]["CountryCode"] in enum(sell, "CountryCode")
    assert p11.build_referral("t", "s")["Origin"] in enum(sell, "OpportunityOrigin")
    start = p04.build_start_engagement("t", "O1")["AwsSubmission"]
    involvement = sell.operation_model("StartEngagementFromOpportunityTask").input_shape.members["AwsSubmission"].members["InvolvementType"]
    assert start["InvolvementType"] in involvement.enum
    assert p04.build_associate("O1")["RelatedEntityType"] in enum(sell, "RelatedEntityType")
    assert p04.build_approval_copy({"Id": "O1", "LifeCycle": {}})["LifeCycle"]["ReviewStatus"] in enum(sell, "ReviewStatus")
    contact = {"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "C"}
    assert p01.build_create_partner(contact, "t")["PrimarySolutionType"] in enum(acct, "PrimarySolutionType")
    row = p09.allocation("CREATE", "O1", "123456789012", "40.00", 2026, 12)
    action = rev.operation_model("StartRevenueAttributionAllocationsTask").input_shape.members["RevenueShareAllocations"].member.members["Action"]
    assert row["Action"] in action.enum
    assert p09.build_create_attribution("t", "n")["TenancyModel"] in enum(rev, "TenancyModel")


def test_only_two_probes_name_the_live_catalog():
    allowed = {"p01_identity.py", "p14_scope.py"}
    for path in (ROOT / "probes").glob("p*.py"):
        text = path.read_text(encoding="utf-8").replace('"TargetCompany": "AWS"', "")
        names_live = re.search(r"[\"']AWS[\"']", text) is not None
        assert names_live == (path.name in allowed), path.name


def test_no_account_numbers_in_source():
    allowed = {"123456789012", "111122223333", "444455556666", "123412345678", "100000000001"}
    for folder in ("probes", "src", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            for run in re.findall(r"(?<![\d-])\d{12}(?!\d)", path.read_text(encoding="utf-8")):
                assert run in allowed, f"{path}: {run}"


def test_no_key_like_text_in_source():
    for folder in ("probes", "src", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for hit in re.findall(r"AKIA[0-9A-Z]{16}", text):
                assert hit == "AKIAFAKEFAKEFAKE0000", f"{path}: key-like text"


def test_make_client_uses_us_east_1_and_retries():
    import _common
    session = boto3.Session(aws_access_key_id="a", aws_secret_access_key="b", region_name="us-east-1")
    client = _common.make_client(session, "partnercentral-selling")
    assert client.meta.region_name == "us-east-1"
    assert client.meta.config.retries["total_max_attempts"] == 6  # botocore counts 5 retries plus the first try
