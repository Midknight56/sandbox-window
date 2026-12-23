import pytest

from pckit import revenue
from pckit.fake import FakePartnerCentral
from tests.samples import launched, row


@pytest.fixture
def fake(now):
    f = FakePartnerCentral(clock=now)
    f.add_solution("S-1000001")
    return f


@pytest.fixture
def client(fake):
    return fake.client("partnercentral-revenue-measurement")


def test_month_bounds_leap_february():
    assert revenue.month_bounds(2028, 2) == ("2028-02-01", "2028-02-29")
    assert revenue.month_bounds(2027, 2) == ("2027-02-01", "2027-02-28")
    assert revenue.month_bounds(2026, 12) == ("2026-12-01", "2026-12-31")


def test_month_bounds_bad_month():
    with pytest.raises(ValueError):
        revenue.month_bounds(2026, 0)


def test_create_get_list_attribution(settings, client):
    made = revenue.create_attribution(settings, "Suite (fictional)", "MULTI_TENANT", description="d", client=client)
    assert made["Id"].startswith("ra-") and made["Revision"] == "1"
    assert revenue.get_attribution(settings, made["Id"], client=client)["Name"] == "Suite (fictional)"
    assert [a["Id"] for a in revenue.list_attributions(settings, client=client)] == [made["Id"]]


def test_start_allocations_refuses_251(settings, client):
    rows = [row("O1", "0.01")] * 251
    with pytest.raises(ValueError) as e:
        revenue.start_allocations(settings, "ra-1", "1", rows, "d", client=client)
    assert "250" in str(e.value)


def test_start_allocations_accepts_250_shape(settings, client):
    seen = {}

    class C:
        def start_revenue_attribution_allocations_task(self, **kw):
            seen.update(kw)
            return {"TaskId": "raatask-0123456789abc", "Status": "IN_PROGRESS"}

    revenue.start_allocations(settings, "ra-1", "1", [row("O1", "0.01")] * 250, "d", client=C())
    assert len(seen["RevenueShareAllocations"]) == 250 and seen["Catalog"] == "Sandbox" and seen["ClientToken"]


def test_start_allocations_checks_the_percent_pattern(settings, client):
    with pytest.raises(ValueError) as e:
        revenue.start_allocations(settings, "ra-1", "1", [row("O1", "12.345")], "d", client=client)
    assert "12.345" in str(e.value)


def test_start_allocations_checks_required_keys(settings, client):
    bad = row("O1")
    del bad["EffectiveUntil"]
    with pytest.raises(ValueError):
        revenue.start_allocations(settings, "ra-1", "1", [bad], "d", client=client)


def test_start_allocations_update_needs_an_id(settings, client):
    with pytest.raises(ValueError):
        revenue.start_allocations(settings, "ra-1", "1", [row("O1", action="UPDATE")], "d", client=client)


def test_wait_task_polls_until_complete(settings, client, fake):
    fake.task_polls_before_done = 2
    attribution = revenue.create_attribution(settings, "S (fictional)", "MULTI_TENANT", client=client)["Id"]
    opp = launched(fake)
    revenue.start_allocations(settings, attribution, "1", [row(opp)], "d", client=client)
    sleeps = []
    task = revenue.wait_task(settings, attribution, sleep=sleeps.append, client=client)
    assert task["Status"] == "COMPLETE" and sleeps == [5, 5]


def test_wait_task_returns_failed_with_errors(settings, client):
    attribution = revenue.create_attribution(settings, "S (fictional)", "MULTI_TENANT", client=client)["Id"]
    revenue.start_allocations(settings, attribution, "1", [row("O0000000001")], "d", client=client)
    task = revenue.wait_task(settings, attribution, sleep=lambda s: None, client=client)
    assert task["Status"] == "FAILED" and task["ErrorDetailList"][0]["ErrorCode"] == "RESOURCE_NOT_FOUND"


def test_wait_task_times_out(settings):
    class C:
        def get_revenue_attribution_allocations_task(self, **kw):
            return {"Status": "IN_PROGRESS"}

    with pytest.raises(TimeoutError):
        revenue.wait_task(settings, "ra-1", max_seconds=12, sleep=lambda s: None, client=C())


def test_list_allocations_pages_of_500_and_filters(settings):
    calls = []

    class C:
        def list_revenue_attribution_allocations(self, **kw):
            calls.append(kw)
            return {"RevenueAttributionAllocationSummaries": [{"RevenueAttributionAllocationId": str(len(calls))}],
                    **({"NextToken": "n"} if len(calls) < 2 else {})}

    out = list(revenue.list_allocations(settings, "ra-1", after_from="2026-12-01", before_from="2027-01-01",
                                        status="ACTIVE", client=C()))
    assert len(out) == 2
    assert calls[0]["MaxResults"] == 500 and calls[0]["AfterEffectiveFrom"] == "2026-12-01"
    assert calls[0]["BeforeEffectiveFrom"] == "2027-01-01" and calls[0]["StatusFilter"] == "ACTIVE"
    assert calls[1]["NextToken"] == "n"
