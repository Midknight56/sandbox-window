import pytest
from botocore.exceptions import ClientError

from pckit import selling, tidy
from pckit.config import Settings
from pckit.fake import FakePartnerCentral
from pckit.guard import LiveCatalogRefused
from tests.samples import create_body


@pytest.fixture
def fake(now):
    return FakePartnerCentral(clock=now)


@pytest.fixture
def client(fake):
    return fake.client("partnercentral-selling")


def make(settings, client, name, status=None, comments=None):
    body = create_body(f"{name} (fictional)")
    oid = selling.create_opportunity(settings, body, client=client)["Id"]
    if status:
        selling.play_aws_review(settings, oid, status, comments, client=client)
    return oid


def life(settings, client, oid):
    return selling.get_opportunity(settings, oid, client=client)["LifeCycle"]


class Waits:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1


def test_a_record_pending_submission_is_approved_then_closed(settings, client):
    oid = make(settings, client, "A")
    waits = Waits()
    out = tidy.close_opportunity(settings, oid, client=client, wait=waits)
    assert out["steps"] == ["approve", "close"] and out["closed"] is True
    assert life(settings, client, oid)["Stage"] == "Closed Lost"
    assert life(settings, client, oid)["ClosedLostReason"] == tidy.CLOSE_REASON
    assert waits.n == 2                                   # one wait before each write


def test_an_approved_record_needs_one_write(settings, client):
    oid = make(settings, client, "A", "Approved")
    waits = Waits()
    out = tidy.close_opportunity(settings, oid, client=client, wait=waits)
    assert out["steps"] == ["close"] and waits.n == 1


def test_a_record_that_aws_asked_to_change_is_approved_first(settings, client):
    oid = make(settings, client, "A", "Action Required", "Add a date")
    out = tidy.close_opportunity(settings, oid, client=client)
    assert out["steps"] == ["approve", "close"] and out["review_before"] == "Action Required"
    assert life(settings, client, oid)["Stage"] == "Closed Lost"


def test_a_closed_record_is_left_alone(settings, client):
    oid = make(settings, client, "A", "Approved")
    tidy.close_opportunity(settings, oid, client=client)
    waits = Waits()
    out = tidy.close_opportunity(settings, oid, client=client, wait=waits)
    assert out["closed"] is False and out["skipped"] == "already Closed Lost" and waits.n == 0


def test_the_reason_must_be_one_the_service_lists(settings, client):
    oid = make(settings, client, "A")
    with pytest.raises(ValueError):
        tidy.close_opportunity(settings, oid, reason="Because", client=client)
    out = tidy.close_opportunity(settings, oid, reason="Price", client=client)
    assert life(settings, client, oid)["ClosedLostReason"] == "Price" and out["closed"]


def test_only_the_sandbox_catalog(settings, client):
    live = Settings(key_file=None, profile=None, data_dir=settings.data_dir, source_product="x", catalog="AWS")
    with pytest.raises(LiveCatalogRefused):
        tidy.close_opportunity(live, "O1", client=client)
    with pytest.raises(LiveCatalogRefused):
        tidy.close_many(live, [{"Id": "O1"}], client=client)


def test_leftovers_skip_what_is_kept_and_what_is_closed(settings, client):
    keep = make(settings, client, "Keep")
    other = make(settings, client, "Other")
    done = make(settings, client, "Done", "Approved")
    tidy.close_opportunity(settings, done, client=client)
    records = list(selling.list_opportunities(settings, client=client))
    idents = {r["Id"]: r["PartnerOpportunityIdentifier"] for r in records}
    found = tidy.leftovers(records, keep_identifiers={idents[keep]})
    assert [r["Id"] for r in found] == [other]
    assert [r["Id"] for r in tidy.leftovers(records, keep_identifiers=set(), keep_ids={keep})] == [other]


def test_close_many_reports_each_result_and_goes_on_after_an_error(settings, client):
    a, b = make(settings, client, "A"), make(settings, client, "B")
    records = [{"Id": a}, {"Id": "O999"}, {"Id": b}]
    results = tidy.close_many(settings, records, client=client)
    assert [r["closed"] for r in results] == [True, False, True]
    assert "ResourceNotFoundException" in results[1]["error"]
    assert life(settings, client, b)["Stage"] == "Closed Lost"


def test_close_many_masks_account_numbers_in_errors(settings):
    class Broken:
        def get_opportunity(self, **kw):
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "Account 444455556666 may not do this."},
                               "ResponseMetadata": {"HTTPStatusCode": 403}}, "GetOpportunity")

    out = tidy.close_many(settings, [{"Id": "O1"}], client=Broken())
    assert "444455556666" not in out[0]["error"] and "4444" in out[0]["error"]


def test_close_many_waits_before_every_write(settings, client):
    ids = [make(settings, client, n) for n in ("A", "B", "C")]
    waits = Waits()
    tidy.close_many(settings, [{"Id": i} for i in ids], client=client, wait=waits)
    assert waits.n == 6
