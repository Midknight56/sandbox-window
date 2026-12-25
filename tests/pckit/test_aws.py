import json
from dataclasses import replace
from datetime import timedelta

import boto3
import pytest
from botocore.exceptions import ClientError

from pckit import aws, config


def write_key(tmp_path):
    path = tmp_path / "key.local.json"
    path.write_text(json.dumps({"aws_access_key_id": "AKIAFAKEFAKEFAKE0000",
                                "aws_secret_access_key": "fake-secret-for-tests",
                                "region": "us-east-1", "user": "u"}), encoding="utf-8")
    return path


def test_session_from_key_file(settings, tmp_path):
    from dataclasses import replace
    s = replace(settings, key_file=write_key(tmp_path))
    session = aws.session(s)
    assert session.get_credentials().access_key == "AKIAFAKEFAKEFAKE0000"
    assert session.region_name == "us-east-1"


def test_session_uses_profile_when_no_key_file(settings, monkeypatch):
    from dataclasses import replace
    seen = {}
    monkeypatch.setattr(boto3, "Session", lambda **kw: seen.update(kw) or object())
    aws.session(replace(settings, profile="work"))
    assert seen["profile_name"] == "work"


def test_session_needs_a_source(settings):
    with pytest.raises(ValueError):
        aws.session(settings)


def test_client_refuses_unknown_service(settings, boto_session):
    with pytest.raises(ValueError):
        aws.client(settings, "iam", session=boto_session)


def test_client_defaults(settings, boto_session):
    c = aws.client(settings, "partnercentral-selling", session=boto_session)
    assert c.meta.region_name == "us-east-1"
    assert c.meta.config.retries["mode"] == "standard"
    assert "Test App" in c.meta.config.user_agent_extra


def test_client_region_for_cloudformation(settings, boto_session):
    c = aws.client(settings, "cloudformation", region="eu-west-1", session=boto_session)
    assert c.meta.region_name == "eu-west-1"


def test_client_ignores_region_for_partner_central(settings, boto_session):
    c = aws.client(settings, "partnercentral-selling", region="eu-west-1", session=boto_session)
    assert c.meta.region_name == "us-east-1"


def test_account_id_is_cached(settings, monkeypatch):
    calls = []

    class Sts:
        def get_caller_identity(self):
            calls.append(1)
            return {"Account": "444455556666"}

    monkeypatch.setattr(aws, "client", lambda s, service, **kw: Sts())
    aws._ACCOUNT_CACHE.clear()
    assert aws.account_id(settings) == "444455556666"
    assert aws.account_id(settings) == "444455556666"
    assert len(calls) == 1


def benefit_error():
    return ClientError({"Error": {"Code": "AccessDeniedException", "Message": "needs a benefit"},
                        "Reason": "INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE",
                        "ResponseMetadata": {"HTTPStatusCode": 400}}, "ListOpportunities")


def test_warmup_retries_the_benefit_reason_after_partner_creation(settings, now):
    aws.mark_partner_created(settings, now=now())
    tries = []

    def fn(**kw):
        tries.append(1)
        if len(tries) < 3:
            raise benefit_error()
        return {"ok": True}

    sleeps = []
    out = aws.invoke(settings, fn, now=now, sleep=lambda s: (sleeps.append(s), now.advance(seconds=s)), x=1)
    assert out == {"ok": True} and len(tries) == 3 and len(sleeps) == 2


def test_warmup_does_not_retry_without_a_marker(settings, now):
    def fn(**kw):
        raise benefit_error()
    with pytest.raises(ClientError):
        aws.invoke(settings, fn, now=now, sleep=lambda s: None)


def test_warmup_does_not_retry_after_the_window(settings, now):
    aws.mark_partner_created(settings, now=now())
    now.advance(seconds=aws.WARMUP_SECONDS + 1)
    def fn(**kw):
        raise benefit_error()
    with pytest.raises(ClientError):
        aws.invoke(settings, fn, now=now, sleep=lambda s: None)


def test_warmup_gives_up_when_the_window_ends(settings, now):
    aws.mark_partner_created(settings, now=now())
    def fn(**kw):
        raise benefit_error()
    with pytest.raises(ClientError):
        aws.invoke(settings, fn, now=now, sleep=lambda s: now.advance(seconds=s))


def test_other_errors_are_not_retried(settings, now):
    aws.mark_partner_created(settings, now=now())
    tries = []
    def fn(**kw):
        tries.append(1)
        raise ClientError({"Error": {"Code": "ValidationException", "Message": "bad"},
                           "Reason": "REQUEST_VALIDATION_FAILED", "ResponseMetadata": {}}, "X")
    with pytest.raises(ClientError):
        aws.invoke(settings, fn, now=now, sleep=lambda s: None)
    assert len(tries) == 1


def test_no_key_and_no_profile_says_in_words_what_to_set(settings):
    with pytest.raises(ValueError) as caught:
        aws.session(settings)
    text = str(caught.value)
    assert "PCKIT_KEY_FILE" in text and "PCKIT_PROFILE" in text


def test_an_unreadable_key_file_names_the_file_not_the_content(settings, tmp_path):
    missing = tmp_path / "nothing-here.json"
    with pytest.raises(ValueError) as caught:
        aws.session(replace(settings, key_file=missing))
    assert str(missing) in str(caught.value)
