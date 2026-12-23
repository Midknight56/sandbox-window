import json
from datetime import datetime, timezone

import pytest
from botocore.exceptions import ClientError

from pckit.cassette import Cassette


class Svc:
    def __init__(self):
        self.calls = 0

    def get_thing(self, **kw):
        self.calls += 1
        return {"Id": "O1", "Owner": "jo@corp.io", "Account": "123456789012",
                "When": datetime(2026, 12, 22, tzinfo=timezone.utc), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def bad(self, **kw):
        raise ClientError({"Error": {"Code": "ConflictException", "Message": "stale"}, "ResponseMetadata": {"HTTPStatusCode": 409}}, "Bad")


class Dead:
    def __getattr__(self, name):
        def boom(**kw):
            raise AssertionError("network used in replay")
        return boom


def test_cassette_replay_uses_no_network(tmp_path):
    path = tmp_path / "c.jsonl"
    rec = Cassette(path, "record")
    live = rec.wrap(Svc(), "svc")
    first = live.get_thing(Identifier="O1")
    replay = Cassette(path, "replay").wrap(Dead(), "svc")
    again = replay.get_thing(Identifier="O1")
    assert again["Id"] == first["Id"]


def test_cassette_scrubs_accounts_and_emails(tmp_path):
    path = tmp_path / "c.jsonl"
    Cassette(path, "record").wrap(Svc(), "svc").get_thing(Identifier="O1", Contact="kim@corp.io", Acct="123456789012")
    text = path.read_text(encoding="utf-8")
    assert "123456789012" not in text and "corp.io" not in text
    assert "user1@example.com" in text or "user2@example.com" in text


def test_cassette_lines_have_the_documented_keys(tmp_path):
    path = tmp_path / "c.jsonl"
    Cassette(path, "record").wrap(Svc(), "svc").get_thing(Identifier="O1")
    line = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert set(line) >= {"seq", "utc", "kind", "service", "operation", "request", "response"}
    assert line["kind"] == "api" and line["operation"] == "get_thing" and line["seq"] == 1


def test_cassette_miss_names_the_call(tmp_path):
    path = tmp_path / "c.jsonl"
    Cassette(path, "record").wrap(Svc(), "svc").get_thing(Identifier="O1")
    replay = Cassette(path, "replay").wrap(Dead(), "svc")
    with pytest.raises(KeyError) as e:
        replay.get_thing(Identifier="O2")
    assert "get_thing" in str(e.value) and "svc" in str(e.value)


def test_cassette_replays_repeated_calls_in_order(tmp_path):
    path = tmp_path / "c.jsonl"

    class Counter:
        n = 0

        def tick(self, **kw):
            Counter.n += 1
            return {"n": Counter.n}

    live = Cassette(path, "record").wrap(Counter(), "svc")
    live.tick(), live.tick()
    replay = Cassette(path, "replay").wrap(Dead(), "svc")
    assert [replay.tick()["n"], replay.tick()["n"], replay.tick()["n"]] == [1, 2, 2]


def test_cassette_records_and_replays_errors(tmp_path):
    path = tmp_path / "c.jsonl"
    with pytest.raises(ClientError):
        Cassette(path, "record").wrap(Svc(), "svc").bad(Identifier="O1")
    with pytest.raises(ClientError) as e:
        Cassette(path, "replay").wrap(Dead(), "svc").bad(Identifier="O1")
    assert e.value.response["Error"]["Code"] == "ConflictException"


def test_cassette_off_passes_through(tmp_path):
    svc = Svc()
    wrapped = Cassette(tmp_path / "c.jsonl", "off").wrap(svc, "svc")
    wrapped.get_thing()
    assert svc.calls == 1 and not (tmp_path / "c.jsonl").exists()


def test_cassette_mcp_kind_roundtrip(tmp_path):
    path = tmp_path / "c.jsonl"
    rec = Cassette(path, "record")
    rec.record("mcp", "partnercentral-agents-mcp", "tools/list", {"params": {}}, {"tools": [1]})
    rep = Cassette(path, "replay")
    assert rep.replay("mcp", "partnercentral-agents-mcp", "tools/list", {"params": {}}) == {"tools": [1]}


def test_cassette_bad_mode(tmp_path):
    with pytest.raises(ValueError):
        Cassette(tmp_path / "c.jsonl", "maybe")


def test_fake_ids_stay_stable_between_runs(tmp_path):
    path = tmp_path / "c.jsonl"
    Cassette(path, "record").wrap(Svc(), "svc").get_thing(Acct="123456789012")
    second = Cassette(path, "record")
    second.wrap(Svc(), "svc").get_thing(Acct="123456789012")
    lines = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    assert lines[0]["request"] == lines[1]["request"]
