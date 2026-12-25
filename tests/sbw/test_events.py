import json

from sandbox_window import events, seed


class Sqs:
    def __init__(self, messages=None, exists=True):
        self.messages, self.deleted, self.exists, self.calls = list(messages or []), [], exists, []

    def get_queue_url(self, QueueName):
        if not self.exists:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "AWS.SimpleQueueService.NonExistentQueue", "Message": "no"}}, "GetQueueUrl")
        return {"QueueUrl": f"https://sqs/{QueueName}"}

    def receive_message(self, **kw):
        self.calls.append(kw)
        out, self.messages = self.messages[:kw["MaxNumberOfMessages"]], self.messages[kw["MaxNumberOfMessages"]:]
        return {"Messages": out} if out else {}

    def delete_message(self, **kw):
        self.deleted.append(kw["ReceiptHandle"])


def message(handle, detail_type="Opportunity Updated", identifier="O1", catalog="Sandbox"):
    body = {"detail-type": detail_type, "source": "aws.partnercentral-selling", "time": "2026-12-22T12:00:00Z",
            "detail": {"catalog": catalog, "opportunity": {"identifier": identifier}}}
    return {"ReceiptHandle": handle, "Body": json.dumps(body)}


def test_poller_reports_changes_since(ctx, now):
    seed.seed(ctx, "launch-day")
    poller = events.Poller(ctx, since=(now() - __import__("datetime").timedelta(minutes=15)).isoformat())
    first = poller.poll()
    assert len(first) == 3 and all(e.detail_type == "Opportunity Updated (polled)" for e in first)
    assert poller.poll() == []
    now.advance(minutes=1)
    ctx.backend.touch(first[0].identifier, {"LifeCycle": {"NextSteps": "changed"}})
    again = poller.poll()
    assert [e.identifier for e in again] == [first[0].identifier]


def test_poller_without_since_starts_from_now(ctx, now):
    seed.seed(ctx, "launch-day")
    now.advance(minutes=1)
    assert events.Poller(ctx).poll() == []


def test_queue_reader_deletes_after_parse(settings, now):
    sqs = Sqs([message("h1"), {"ReceiptHandle": "bad", "Body": "not json"}, message("h2", "Opportunity Created", "O2")])
    reader = events.QueueReader(settings, sqs=sqs)
    got = reader.poll()
    assert [(e.detail_type, e.identifier) for e in got] == [("Opportunity Updated", "O1"), ("Opportunity Created", "O2")]
    assert sqs.deleted == ["h1", "h2"]
    assert sqs.calls[0]["WaitTimeSeconds"] == 10 and sqs.calls[0]["MaxNumberOfMessages"] == 10
    assert sqs.calls[0]["QueueUrl"].endswith("pc-sandbox-events")


def test_queue_reader_ignores_other_catalogs(settings):
    sqs = Sqs([message("h1", catalog="AWS")])
    assert events.QueueReader(settings, sqs=sqs).poll() == []
    assert sqs.deleted == ["h1"]


def test_invitation_event_finds_its_identifier(settings):
    body = {"detail-type": "Engagement Invitation Created", "time": "2026-12-22T12:00:00Z",
            "detail": {"catalog": "Sandbox", "engagementInvitation": {"identifier": "engi-0123456789abc"}}}
    sqs = Sqs([{"ReceiptHandle": "h", "Body": json.dumps(body)}])
    assert events.QueueReader(settings, sqs=sqs).poll()[0].identifier == "engi-0123456789abc"


def test_source_prefers_the_queue_when_it_exists(ctx):
    assert isinstance(events.source(ctx, sqs=Sqs(exists=True)), events.QueueReader)


def test_source_falls_back_to_the_poller(ctx):
    assert isinstance(events.source(ctx, sqs=Sqs(exists=False)), events.Poller)


def test_collect_stores_events_for_the_page(ctx, now):
    seed.seed(ctx, "launch-day")
    poller = events.Poller(ctx, since=(now() - __import__("datetime").timedelta(minutes=15)).isoformat())
    assert len(events.collect(ctx, poller)) == 3
    assert len(ctx.store.events()) == 3
    assert ctx.store.events()[0]["catalog"] == "Sandbox"


# the shapes of the engagement events seen on the queue, with invented ids
def test_identifier_from_the_real_engagement_events(settings):
    cases = {
        "Engagement Member Added": ({"engagement": {"id": "eng-1aaaa1bbbb2ccc"}, "engagementMember": {"accountId": "111122223333"}}, "eng-1aaaa1bbbb2ccc"),
        "Engagement Resource Snapshot Created": ({"resourceSnapshot": {"arn": "arn:x", "engagementId": "eng-2dddd3eeee4fff", "resourceId": "O10000004"}}, "O10000004"),
        "Engagement Invitation Created": ({"engagementInvitation": {"arn": "arn:y", "id": "engi-3ggggg4hhhhh5", "engagementId": "eng-4iiii5jjjj6kkk"}}, "engi-3ggggg4hhhhh5"),
        "Engagement Created": ({"engagement": {"engagementArn": "arn:z", "engagementId": "eng-5llll6mmmm7nnn"}}, "eng-5llll6mmmm7nnn"),
    }
    for detail_type, (detail, expected) in cases.items():
        body = {"detail-type": detail_type, "time": "2026-12-22T12:00:00Z", "detail": {"catalog": "Sandbox", "schemaVersion": "1", **detail}}
        sqs = Sqs([{"ReceiptHandle": "h", "Body": json.dumps(body)}])
        assert events.QueueReader(settings, sqs=sqs).poll()[0].identifier == expected, detail_type
