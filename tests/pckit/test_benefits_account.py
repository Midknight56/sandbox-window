import json

import pytest

from pckit import account, aws, benefits
from pckit.config import Settings
from pckit.fake import FakePartnerCentral
from pckit.guard import LiveCatalogRefused

LEAD = {"FirstName": "A", "LastName": "B", "Email": "a@example.com", "BusinessTitle": "Founder"}


@pytest.fixture
def fake(now):
    return FakePartnerCentral(clock=now)


def test_benefits_lists(settings, fake):
    fake.benefits = [{"Id": f"b{i}", "Name": f"Benefit {i}"} for i in range(3)]
    client = fake.client("partnercentral-benefits")
    assert len(list(benefits.list_benefits(settings, client=client))) == 3
    assert list(benefits.list_applications(settings, client=client)) == []
    assert list(benefits.list_allocations(settings, client=client)) == []


def test_benefits_status_filter_is_sent(settings):
    seen = {}

    class C:
        def list_benefit_applications(self, **kw):
            seen.update(kw)
            return {"BenefitApplicationSummaries": []}

    list(benefits.list_applications(settings, status=["Approved"], client=C()))
    assert seen["Status"] == ["Approved"] and seen["Catalog"] == "Sandbox"


def test_list_partners(settings, fake):
    assert list(account.list_partners(settings, client=fake.client("partnercentral-account"))) == []


def test_ensure_partner_creates_once_and_marks_the_time(settings, fake, now):
    client = fake.client("partnercentral-account")
    first = account.ensure_sandbox_partner(settings, "Co (fictional)", LEAD, client=client, now=now)
    second = account.ensure_sandbox_partner(settings, "Co (fictional)", LEAD, client=client, now=now)
    assert first["Id"] == second["Id"] and len(fake.partners) == 1
    assert fake.partners[0]["EmailVerificationCode"] == "123456"
    assert aws.in_warmup(settings, now=now())


def test_ensure_partner_needs_the_whole_contact(settings, fake, now):
    with pytest.raises(ValueError):
        account.ensure_sandbox_partner(settings, "Co", {"FirstName": "A"}, client=fake.client("partnercentral-account"), now=now)


def test_ensure_partner_refuses_the_live_catalog(settings, fake, now):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    with pytest.raises(LiveCatalogRefused):
        account.ensure_sandbox_partner(live, "Co", LEAD, client=fake.client("partnercentral-account"), now=now)
