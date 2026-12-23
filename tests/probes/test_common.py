import json
from datetime import datetime, timezone

import pytest
from botocore.exceptions import ClientError

import _common as c

FAKE_KEY = {
    "aws_access_key_id": "AKIAFAKEFAKEFAKE0000",
    "aws_secret_access_key": "fake-secret-value-for-tests-only",
    "region": "us-east-1",
    "user": "test-user",
}


def write_key(tmp_path, data=None):
    path = tmp_path / "key.local.json"
    path.write_text(json.dumps(FAKE_KEY if data is None else data), encoding="utf-8")
    return path


def test_mask_replaces_12_digit_run():
    assert c.mask("acct 444455556666 end") == "acct 4444\u2022\u2022\u2022\u20226666 end"


def test_mask_leaves_other_digit_runs():
    assert c.mask("12345678901") == "12345678901"
    assert c.mask("1234567890123") == "1234567890123"


def test_mask_catches_run_next_to_letters():
    assert "444455556666" not in c.mask("arn:aws:iam::444455556666:user/x")


def test_scrub_drops_credential_keys_and_masks_values():
    out = c.scrub({"aws_secret_access_key": "abc", "Authorization": "AWS4-HMAC-SHA256 x",
                   "note": "id 444455556666", "sessionId": "session-1"})
    assert out["aws_secret_access_key"] == "<removed>"
    assert out["Authorization"] == "<removed>"
    assert "444455556666" not in out["note"]
    assert out["sessionId"] == "session-1"


def test_scrub_removes_signature_text():
    out = c.scrub({"text": "Credential=AKIAFAKEFAKEFAKE0000/20261222/us-east-1 Signature=abcdef"})
    assert "AKIAFAKEFAKEFAKE0000" not in out["text"]
    assert "Signature=abcdef" not in out["text"]


def test_save_writes_stamped_masked_file(tmp_path):
    now = datetime(2026, 12, 22, 3, 15, 0, tzinfo=timezone.utc)
    path = c.save("P01", {"account": "444455556666"}, out_dir=tmp_path, now=now)
    assert path.name == "P01-20261222T031500Z.json"
    text = path.read_text(encoding="utf-8")
    assert "444455556666" not in text
    assert "4444\u2022\u2022\u2022\u20226666" in text


def test_load_key_reads_fields(tmp_path):
    key = c.load_key(write_key(tmp_path))
    assert key.access_key_id == FAKE_KEY["aws_access_key_id"]
    assert key.region == "us-east-1"
    assert FAKE_KEY["aws_secret_access_key"] not in repr(key)


def test_load_key_missing_file_message_has_no_secret(tmp_path):
    with pytest.raises(c.KeyFileError) as err:
        c.load_key(tmp_path / "nope.json")
    assert "nope.json" in str(err.value)


def test_load_key_names_missing_field_only(tmp_path):
    data = dict(FAKE_KEY)
    del data["aws_secret_access_key"]
    with pytest.raises(c.KeyFileError) as err:
        c.load_key(write_key(tmp_path, data))
    text = str(err.value)
    assert "aws_secret_access_key" in text
    assert FAKE_KEY["aws_access_key_id"] not in text


def test_load_key_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("PCKIT_KEY_FILE", str(write_key(tmp_path)))
    assert c.load_key().user == "test-user"


def test_load_key_region_defaults(tmp_path):
    data = dict(FAKE_KEY)
    del data["region"]
    assert c.load_key(write_key(tmp_path, data)).region == "us-east-1"


def test_load_session_uses_key(tmp_path):
    session = c.load_session(write_key(tmp_path))
    creds = session.get_credentials()
    assert creds.access_key == FAKE_KEY["aws_access_key_id"]
    assert session.region_name == "us-east-1"


def test_load_fact_reads_newest_file(tmp_path):
    (tmp_path / "P04-20261222T010000Z.json").write_text(json.dumps({"facts": {"opportunity_id": "O1"}}))
    (tmp_path / "P04-20261222T020000Z.json").write_text(json.dumps({"facts": {"opportunity_id": "O2"}}))
    assert c.load_fact("P04", "opportunity_id", out_dir=tmp_path) == "O2"


def test_load_fact_missing_raises(tmp_path):
    with pytest.raises(LookupError):
        c.load_fact("P04", "opportunity_id", out_dir=tmp_path)


def test_call_wraps_success():
    out = c.call(lambda **kw: {"Value": kw["x"], "ResponseMetadata": {"HTTPStatusCode": 200}}, x=1)
    assert out["ok"] is True
    assert out["response"]["Value"] == 1
    assert out["http_status"] == 200


def test_call_wraps_client_error():
    def boom(**kw):
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "no"},
                           "ResponseMetadata": {"HTTPStatusCode": 403}}, "ListPartners")
    out = c.call(boom)
    assert out["ok"] is False
    assert out["error"]["code"] == "AccessDeniedException"
    assert out["http_status"] == 403


def test_call_wraps_local_error():
    def boom(**kw):
        raise ValueError("bad param")
    out = c.call(boom)
    assert out["ok"] is False
    assert out["error"]["code"] == "ValueError"
    assert out["error"]["local"] is True


def test_assert_sandbox_write_refuses_other_catalog():
    c.assert_sandbox_write("Sandbox")
    with pytest.raises(RuntimeError):
        c.assert_sandbox_write("AWS")


def test_probe_finish_writes_out_and_results(tmp_path):
    results = tmp_path / "PROBE-RESULTS.md"
    now = datetime(2026, 12, 22, 3, 15, 0, tzinfo=timezone.utc)
    p = c.Probe("P01", "identity", out_dir=tmp_path, results_file=results, now=now)
    p.step("whoami", {"a": 1}, {"ok": True})
    p.fact("opportunity_id", "O123")
    path = p.finish("PASS", decision="none", key_lines=["account 444455556666"])
    assert path.exists()
    body = json.loads(path.read_text(encoding="utf-8"))
    assert body["verdict"] == "PASS"
    assert body["facts"]["opportunity_id"] == "O123"
    text = results.read_text(encoding="utf-8")
    assert "P01" in text and "PASS" in text
    assert "444455556666" not in text


def test_probe_rejects_unknown_verdict(tmp_path):
    p = c.Probe("P01", "identity", out_dir=tmp_path, results_file=tmp_path / "r.md")
    with pytest.raises(ValueError):
        p.finish("MAYBE")


def test_exit_code_for_verdict():
    assert c.exit_code("PASS") == 0
    assert c.exit_code("FAIL") == 1
    assert c.exit_code("UNKNOWN") == 2


def test_say_prints_masked(capsys):
    c.say("acct 444455556666")
    assert "444455556666" not in capsys.readouterr().out
