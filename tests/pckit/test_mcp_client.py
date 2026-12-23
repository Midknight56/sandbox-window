import json

import httpx
import pytest

from pckit import ratelimit
from pckit.errors import AuthFailed, InternalError, InvalidRequest, LimitExceeded, PcError
from pckit.guard import LiveCatalogRefused
from pckit.mcp_client import McpClient

SID = "session-001eea43-1b0f-4883-b39f-00c9a327ccff"


def ok(result, headers=None):
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result},
                          headers={"content-type": "application/json", **(headers or {})})


def err(code, message="x"):
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": code, "message": message}},
                          headers={"content-type": "application/json"})


def reply(text="hi", status="complete"):
    inner = {"role": "assistant", "status": status, "sessionId": SID,
             "content": [{"type": "ASSISTANT_RESPONSE", "content": {"text": text}}]}
    return ok({"content": [{"type": "text", "text": json.dumps(inner)}], "isError": False})


class FakeHttp:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, content=None, headers=None, timeout=None):
        self.calls.append({"url": url, "payload": json.loads(content), "headers": dict(headers)})
        item = self.responses.pop(0)
        return item() if callable(item) else item


class Bucket:
    def __init__(self):
        self.taken = 0

    def acquire(self):
        self.taken += 1


def make(settings, boto_session, *responses, **kw):
    http = FakeHttp(*responses)
    sleeps = []
    client = McpClient(settings, http=http, session=boto_session, sleep=sleeps.append, jitter=lambda: 0.0,
                       bucket=kw.pop("bucket", Bucket()), other_bucket=Bucket(), **kw)
    return client, http, sleeps


def test_sign_adds_sigv4_headers(settings, boto_session):
    client, http, _ = make(settings, boto_session, ok({}))
    client.list_tools()
    auth = http.calls[0]["headers"]["Authorization"]
    assert auth.startswith("AWS4-HMAC-SHA256")
    assert auth.split("Credential=")[1].split(",")[0].endswith("/us-east-1/partnercentral-agents-mcp/aws4_request")
    assert http.calls[0]["url"] == "https://partnercentral-agents-mcp.us-east-1.api.aws/mcp"


def test_payload_ids_count_up(settings, boto_session):
    client, http, _ = make(settings, boto_session, ok({}), ok({}))
    client.initialize()
    client.list_tools()
    assert [c["payload"]["id"] for c in http.calls] == [1, 2]
    assert http.calls[0]["payload"]["method"] == "initialize"
    assert http.calls[0]["payload"]["params"]["clientInfo"]["sourceProduct"] == "Test App"


def test_rpc_retries_limit_exceeded_then_succeeds(settings, boto_session):
    client, http, sleeps = make(settings, boto_session, err(-32004), err(-32004), ok({"a": 1}))
    assert client.list_tools() == {"a": 1}
    assert sleeps == [1, 2]


def test_rpc_gives_up_after_six_waits(settings, boto_session):
    client, http, sleeps = make(settings, boto_session, *[err(-32004)] * 7)
    with pytest.raises(LimitExceeded):
        client.list_tools()
    assert sleeps == [1, 2, 4, 8, 16, 32]


def test_rpc_jitter_adds_to_the_wait(settings, boto_session):
    http = FakeHttp(err(-32004), ok({}))
    sleeps = []
    client = McpClient(settings, http=http, session=boto_session, sleep=sleeps.append, jitter=lambda: 1.0,
                       bucket=Bucket(), other_bucket=Bucket())
    client.list_tools()
    assert 1 < sleeps[0] <= 1.5


def test_rpc_does_not_retry_invalid_request(settings, boto_session):
    client, http, sleeps = make(settings, boto_session, err(-32600))
    with pytest.raises(InvalidRequest):
        client.list_tools()
    assert len(http.calls) == 1 and sleeps == []


def test_rpc_internal_error_three_tries(settings, boto_session):
    client, http, _ = make(settings, boto_session, err(-32603), err(-32603), err(-32603), ok({}))
    with pytest.raises(InternalError):
        client.list_tools()
    assert len(http.calls) == 3


def test_rpc_auth_failed_rebuilds_session_once(settings, boto_session):
    built = []
    http = FakeHttp(err(-32001), ok({"a": 1}))
    client = McpClient(settings, http=http, session=boto_session, session_factory=lambda: built.append(1) or boto_session,
                       sleep=lambda s: None, jitter=lambda: 0.0, bucket=Bucket(), other_bucket=Bucket())
    assert client.list_tools() == {"a": 1}
    assert built == [1]


def test_rpc_auth_failed_twice_raises(settings, boto_session):
    http = FakeHttp(err(-32001), err(-32001))
    client = McpClient(settings, http=http, session=boto_session, session_factory=lambda: boto_session,
                       sleep=lambda s: None, jitter=lambda: 0.0, bucket=Bucket(), other_bucket=Bucket())
    with pytest.raises(AuthFailed):
        client.list_tools()
    assert len(http.calls) == 2


def test_rpc_reads_event_stream_final_message(settings, boto_session):
    text = ('data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progress":0.1,"_meta":{"eventType":"stream_start"}}}\n\n'
            'data: {"jsonrpc":"2.0","id":1,"result":{"a":2}}\n\n')
    stream = httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
    seen = []
    client, http, _ = make(settings, boto_session, stream)
    assert client._rpc("tools/list", {}, on_event=seen.append) == {"a": 2}
    assert len(seen) == 1 and seen[0]["params"]["_meta"]["eventType"] == "stream_start"


def test_rpc_resends_the_session_header_when_one_was_seen(settings, boto_session):
    client, http, _ = make(settings, boto_session, ok({}, headers={"Mcp-Session-Id": "abc"}), ok({}))
    client.initialize()
    client.list_tools()
    assert http.calls[1]["headers"]["Mcp-Session-Id"] == "abc"
    assert "Mcp-Session-Id" not in http.calls[0]["headers"]


def test_http_error_without_json_is_a_pc_error(settings, boto_session):
    client, http, _ = make(settings, boto_session, httpx.Response(403, text="denied", headers={"content-type": "text/html"}))
    with pytest.raises(PcError) as e:
        client.list_tools()
    assert e.value.code == 403


def test_send_message_builds_payload_and_parses(settings, boto_session):
    bucket = Bucket()
    client, http, _ = make(settings, boto_session, reply("hello"), bucket=bucket)
    turn = client.send_message([{"type": "text", "text": "Hi"}], session_id=SID)
    args = http.calls[0]["payload"]["params"]["arguments"]
    assert args == {"content": [{"type": "text", "text": "Hi"}], "catalog": "Sandbox", "sessionId": SID}
    assert http.calls[0]["payload"]["params"]["_meta"] == {"integrator": "Direct", "sourceProduct": "Test App"}
    assert turn.text == "hello" and turn.status == "complete" and turn.session_id == SID
    assert bucket.taken == 1


def test_send_message_streams_when_asked(settings, boto_session):
    client, http, _ = make(settings, boto_session, reply())
    client.send_message([{"type": "text", "text": "Hi"}], on_event=lambda e: None)
    params = http.calls[0]["payload"]["params"]
    assert params["arguments"]["stream"] is True
    assert params["_meta"]["progressToken"]


def test_send_message_refuses_live_catalog_without_env(settings, boto_session, monkeypatch):
    monkeypatch.delenv("PCKIT_ALLOW_LIVE_READ", raising=False)
    client, http, _ = make(settings, boto_session)
    with pytest.raises(LiveCatalogRefused):
        client.send_message([{"type": "text", "text": "Hi"}], catalog="AWS")
    assert http.calls == []


def test_get_session_payload(settings, boto_session):
    client, http, _ = make(settings, boto_session, ok({"content": []}))
    client.get_session(SID)
    p = http.calls[0]["payload"]["params"]
    assert p["name"] == "getSession" and p["arguments"] == {"sessionId": SID, "catalog": "Sandbox"}


def test_the_real_buckets_are_the_default(settings, boto_session):
    client = McpClient(settings, http=FakeHttp(), session=boto_session)
    assert client.bucket is ratelimit.AGENT_MESSAGES and client.other_bucket is ratelimit.AGENT_OTHER
