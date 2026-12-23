import json

import boto3
import httpx
import pytest

import _mcp as m


def fake_session():
    return boto3.Session(aws_access_key_id="AKIAFAKEFAKEFAKE0000",
                         aws_secret_access_key="fake-secret-for-tests", region_name="us-east-1")


def test_initialize_payload_shape():
    p = m.initialize_payload("Sandbox Window", rpc_id=1)
    assert p["jsonrpc"] == "2.0" and p["id"] == 1 and p["method"] == "initialize"
    assert p["params"]["protocolVersion"] == "2025-03-26"
    info = p["params"]["clientInfo"]
    assert info["name"] == "sandbox-window-probe"
    assert info["integrator"] == "Direct" and info["sourceProduct"] == "Sandbox Window"


def test_tools_list_payload():
    assert m.tools_list_payload(2) == {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}


def test_send_message_payload_has_meta_under_params():
    p = m.send_message_payload([m.text_block("hi")], "Sandbox", rpc_id=3, source_product="Sandbox Window")
    assert p["method"] == "tools/call"
    assert p["params"]["name"] == "sendMessage"
    assert p["params"]["arguments"] == {"content": [{"type": "text", "text": "hi"}], "catalog": "Sandbox"}
    assert p["params"]["_meta"] == {"integrator": "Direct", "sourceProduct": "Sandbox Window"}


def test_send_message_payload_session_and_stream():
    p = m.send_message_payload([m.text_block("hi")], "Sandbox", rpc_id=3, source_product="X",
                               session_id="session-1", stream=True)
    assert p["params"]["arguments"]["sessionId"] == "session-1"
    assert p["params"]["arguments"]["stream"] is True


def test_send_message_payload_has_no_session_by_default():
    p = m.send_message_payload([m.text_block("hi")], "Sandbox", rpc_id=3, source_product="X")
    assert "sessionId" not in p["params"]["arguments"]
    assert "stream" not in p["params"]["arguments"]


def test_get_session_payload():
    p = m.get_session_payload("session-1", "Sandbox", rpc_id=4, source_product="X")
    assert p["params"]["name"] == "getSession"
    assert p["params"]["arguments"] == {"sessionId": "session-1", "catalog": "Sandbox"}


def test_approval_response_shape():
    b = m.approval_response_block("tool-1", "approve")
    assert b == {"type": "tool_approval_response", "toolUseId": "tool-1", "decision": "approve"}


def test_approval_response_override_needs_message():
    with pytest.raises(ValueError):
        m.approval_response_block("tool-1", "override")
    b = m.approval_response_block("tool-1", "override", "use 5")
    assert b["message"] == "use 5"


def test_approval_response_rejects_bad_decision():
    with pytest.raises(ValueError):
        m.approval_response_block("tool-1", "maybe")


def test_document_block():
    b = m.document_block("a.txt", "s3://bucket/key?versionId=v1")
    assert b == {"type": "document", "filename": "a.txt", "s3Uri": "s3://bucket/key?versionId=v1"}


def test_parse_event_stream_returns_all_messages():
    text = ('event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress","params":{}}\n\n'
            'data: {"jsonrpc":"2.0","id":3,"result":{"status":"complete"}}\n\n')
    msgs = m.parse_event_stream(text)
    assert len(msgs) == 2
    assert msgs[-1]["result"]["status"] == "complete"


def test_split_response_plain_json():
    r = httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"a": 1}},
                       headers={"content-type": "application/json"})
    out = m.split_response(r)
    assert out["status"] == 200
    assert out["body"]["result"] == {"a": 1}
    assert out["events"] == []


def test_split_response_event_stream_final_message():
    text = ('data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progress":0.1}}\n\n'
            'data: {"jsonrpc":"2.0","id":3,"result":{"status":"complete"}}\n\n')
    r = httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
    out = m.split_response(r)
    assert out["body"]["result"]["status"] == "complete"
    assert len(out["events"]) == 1


def test_split_response_keeps_non_json_text():
    r = httpx.Response(403, text="<html>denied</html>", headers={"content-type": "text/html"})
    out = m.split_response(r)
    assert out["status"] == 403
    assert out["body"] is None
    assert "denied" in out["text"]


def test_public_headers_drop_auth():
    h = m.public_headers({"Authorization": "AWS4 x", "X-Amz-Security-Token": "t", "Mcp-Session-Id": "s",
                          "Content-Type": "application/json"})
    assert "Authorization" not in h and "X-Amz-Security-Token" not in h
    assert h["Mcp-Session-Id"] == "s"


def test_post_signs_with_sigv4(monkeypatch):
    seen = {}

    def fake_post(url, content=None, headers=None, timeout=None):
        seen.update(url=url, content=content, headers=headers)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {}})

    monkeypatch.setattr(httpx, "post", fake_post)
    payload = m.initialize_payload("Sandbox Window")
    m.post(fake_session(), payload)
    auth = seen["headers"]["Authorization"]
    assert auth.startswith("AWS4-HMAC-SHA256")
    assert "/us-east-1/partnercentral-agents-mcp/aws4_request" in auth
    assert seen["url"] == "https://partnercentral-agents-mcp.us-east-1.api.aws/mcp"
    assert json.loads(seen["content"]) == payload


def test_post_adds_extra_headers(monkeypatch):
    seen = {}

    def fake_post(url, content=None, headers=None, timeout=None):
        seen.update(headers=headers)
        return httpx.Response(200, json={})

    monkeypatch.setattr(httpx, "post", fake_post)
    m.post(fake_session(), m.tools_list_payload(2), extra_headers={"Mcp-Session-Id": "abc"})
    assert seen["headers"]["Mcp-Session-Id"] == "abc"


def test_reply_fields_from_result():
    f = m.reply_fields({"result": {"sessionId": "session-1", "status": "complete", "content": []}})
    assert f == {"session_id": "session-1", "status": "complete"}


def test_reply_fields_from_meta():
    f = m.reply_fields({"result": {"_meta": {"sessionId": "session-2", "finalState": "requires_approval"}}})
    assert f == {"session_id": "session-2", "status": "requires_approval"}


def test_reply_fields_error_body():
    f = m.reply_fields({"error": {"code": -32001, "message": "no"}})
    assert f["status"] is None and f["session_id"] is None


def test_reply_text_joins_text_blocks():
    body = {"result": {"content": [{"type": "text", "text": "a"}, {"type": "document"}, {"type": "text", "text": "b"}]}}
    assert m.reply_text(body) == "a\nb"


def test_find_approvals_both_key_styles():
    body = {"result": {"content": [
        {"type": "tool_approval_request", "toolUseId": "t1", "toolName": "n", "parameters": {"x": 1}},
        {"type": "tool_approval_request", "tool_use_id": "t2", "tool_name": "m", "input": {"y": 2}},
    ]}}
    found = m.find_approvals(body)
    assert [a["tool_use_id"] for a in found] == ["t1", "t2"]
    assert found[1]["parameters"] == {"y": 2}


def test_session_id_pattern():
    assert m.SESSION_ID_RE.match("session-550e8400-e29b-41d4-a716-446655440000")
    assert not m.SESSION_ID_RE.match("session-x")


# The real reply shape seen on 22 Dec 2026: the result holds one text block whose text is JSON.
def wrapped(inner):
    return {"result": {"content": [{"type": "text", "text": json.dumps(inner)}], "isError": False}}


REAL = {"role": "assistant", "status": "complete", "sessionId": "session-001eea43-1b0f-4883-b39f-00c9a327ccff",
        "content": [{"type": "serverToolUse", "content": {"name": "thinking", "toolUseId": "t1"}},
                    {"type": "ASSISTANT_RESPONSE", "content": {"text": "Hello there"}}]}


def test_reply_fields_from_json_inside_text():
    f = m.reply_fields(wrapped(REAL))
    assert f == {"session_id": REAL["sessionId"], "status": "complete"}


def test_reply_text_from_json_inside_text():
    assert m.reply_text(wrapped(REAL)) == "Hello there"


def test_find_approvals_inside_text():
    inner = dict(REAL, status="requires_approval", content=[
        {"type": "tool_approval_request", "content": {"toolUseId": "t9", "toolName": "update_opportunity", "parameters": {"a": 1}}}])
    found = m.find_approvals(wrapped(inner))
    assert found == [{"tool_use_id": "t9", "tool_name": "update_opportunity", "parameters": {"a": 1}}]


def test_plain_text_that_is_not_json_is_still_text():
    body = {"result": {"content": [{"type": "text", "text": "just words"}]}}
    assert m.reply_text(body) == "just words"
    assert m.reply_fields(body) == {"session_id": None, "status": None}


def test_find_approvals_real_shape_json_string_in_content_text():
    request = {"tool_use_id": "tooluse_X", "tool_name": "update_opportunity_enhanced",
               "input": {"payload": {"Identifier": "O1", "LifeCycle": {"NextSteps": "Hi."}}},
               "tool_description": "Tool: update_opportunity_enhanced"}
    inner = dict(REAL, status="requires_approval", content=[
        {"type": "tool_approval_request", "content": {"text": json.dumps(request)}, "timestamp": "t"}])
    found = m.find_approvals(wrapped(inner))
    assert found == [{"tool_use_id": "tooluse_X", "tool_name": "update_opportunity_enhanced",
                      "parameters": {"payload": {"Identifier": "O1", "LifeCycle": {"NextSteps": "Hi."}}}}]


def test_has_error_reads_the_rpc_error_member():
    assert m.rpc_error({"error": {"code": -32602, "message": "bad"}}) == {"code": -32602, "message": "bad"}
    assert m.rpc_error({"result": {}}) is None
    assert m.rpc_error(None) is None
