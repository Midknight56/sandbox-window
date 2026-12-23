"""Signed calls to the Partner Central agent door (MCP over HTTPS) for the probes."""
from __future__ import annotations

import json
import re

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

MCP_URL = "https://partnercentral-agents-mcp.us-east-1.api.aws/mcp"
SERVICE = "partnercentral-agents-mcp"
REGION = "us-east-1"
PROTOCOL_VERSION = "2025-03-26"
SESSION_ID_RE = re.compile(r"^session-[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
DECISIONS = ("approve", "reject", "override")


def post(session: boto3.Session, payload: dict, extra_headers: dict | None = None,
        timeout: float = 180.0) -> httpx.Response:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    headers.update(extra_headers or {})
    request = AWSRequest(method="POST", url=MCP_URL, data=body, headers=headers)
    credentials = session.get_credentials().get_frozen_credentials()
    SigV4Auth(credentials, SERVICE, REGION).add_auth(request)
    return httpx.post(MCP_URL, content=body, headers=dict(request.headers), timeout=timeout)


def rpc_payload(method: str, params: dict, rpc_id: int) -> dict:
    return {"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params}


def initialize_payload(source_product: str, rpc_id: int = 1) -> dict:
    return rpc_payload("initialize", {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "sandbox-window-probe", "version": "0.0.1",
                       "integrator": "Direct", "sourceProduct": source_product},
    }, rpc_id)


def tools_list_payload(rpc_id: int = 2) -> dict:
    return rpc_payload("tools/list", {}, rpc_id)


def _tool_call(name: str, arguments: dict, rpc_id: int, source_product: str) -> dict:
    return rpc_payload("tools/call", {
        "name": name,
        "arguments": arguments,
        "_meta": {"integrator": "Direct", "sourceProduct": source_product},
    }, rpc_id)


def send_message_payload(content: list[dict], catalog: str, rpc_id: int, source_product: str,
                         session_id: str | None = None, stream: bool = False) -> dict:
    arguments: dict = {"content": content, "catalog": catalog}
    if session_id:
        arguments["sessionId"] = session_id
    if stream:
        arguments["stream"] = True
    return _tool_call("sendMessage", arguments, rpc_id, source_product)


def get_session_payload(session_id: str, catalog: str, rpc_id: int, source_product: str) -> dict:
    return _tool_call("getSession", {"sessionId": session_id, "catalog": catalog}, rpc_id, source_product)


def text_block(text: str) -> dict:
    return {"type": "text", "text": text}


def document_block(filename: str, s3_uri: str) -> dict:
    return {"type": "document", "filename": filename, "s3Uri": s3_uri}


def approval_response_block(tool_use_id: str, decision: str, message: str | None = None) -> dict:
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    if decision == "override" and not message:
        raise ValueError("An override needs a message.")
    block = {"type": "tool_approval_response", "toolUseId": tool_use_id, "decision": decision}
    if message:
        block["message"] = message
    return block


def parse_event_stream(text: str) -> list[dict]:
    """Read the `data:` lines of an event stream. Lines that are not JSON are skipped."""
    messages = []
    for line in text.splitlines():
        if line.startswith("data:"):
            try:
                messages.append(json.loads(line[5:].strip()))
            except ValueError:
                continue
    return messages


def public_headers(headers) -> dict:
    """Headers that are safe to save: nothing that signs or carries a token."""
    hidden = {"authorization", "x-amz-security-token"}
    return {k: v for k, v in dict(headers).items() if k.lower() not in hidden}


def split_response(response: httpx.Response) -> dict:
    """status, headers, body (the final JSON-RPC message or None), events (earlier messages), text."""
    kind = response.headers.get("content-type", "")
    events: list[dict] = []
    body = None
    if "text/event-stream" in kind:
        messages = parse_event_stream(response.text)
        finals = [m for m in messages if "result" in m or "error" in m]
        body = finals[-1] if finals else None
        events = [m for m in messages if m is not body]
    else:
        try:
            body = response.json()
        except ValueError:
            body = None
    return {"status": response.status_code, "headers": public_headers(response.headers),
            "body": body, "events": events, "text": response.text if body is None else ""}


def _inner(body: dict | None) -> dict | None:
    """The reply the agent wrote as JSON inside a text block, or None.
    Seen on 22 Dec 2026: result.content[0].text is a JSON string with role, status, content and sessionId."""
    blocks = ((body or {}).get("result") or {}).get("content") or []
    for block in blocks:
        if block.get("type") == "text":
            try:
                data = json.loads(block.get("text", ""))
            except ValueError:
                continue
            if isinstance(data, dict) and ("status" in data or "sessionId" in data or "content" in data):
                return data
    return None


def reply_fields(body: dict | None) -> dict:
    """sessionId and status. They sit inside the text JSON, or in `result`, or in `result._meta` (`finalState`)."""
    result = (body or {}).get("result") or {}
    inner = _inner(body) or {}
    meta = result.get("_meta") or {}
    return {"session_id": inner.get("sessionId") or result.get("sessionId") or meta.get("sessionId"),
            "status": inner.get("status") or result.get("status") or meta.get("finalState")}


def reply_text(body: dict | None) -> str:
    inner = _inner(body)
    if inner is not None:
        parts = []
        for block in inner.get("content") or []:
            if block.get("type") == "ASSISTANT_RESPONSE":
                parts.append((block.get("content") or {}).get("text", ""))
            elif block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts)
    blocks = ((body or {}).get("result") or {}).get("content") or []
    return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")


def find_approvals(body: dict | None) -> list[dict]:
    """Approval requests in either key style (camelCase or snake_case), flat or under `content`."""
    inner = _inner(body)
    blocks = (inner or {}).get("content") if inner is not None else ((body or {}).get("result") or {}).get("content")
    found = []
    for block in blocks or []:
        if block.get("type") != "tool_approval_request":
            continue
        data = {**block, **(block.get("content") or {})}
        # Seen on 22 Dec 2026: the request is a JSON string in content.text, with snake_case keys.
        if isinstance(data.get("text"), str):
            try:
                data = {**data, **json.loads(data["text"])}
            except ValueError:
                pass
        found.append({
            "tool_use_id": data.get("toolUseId") or data.get("tool_use_id"),
            "tool_name": data.get("toolName") or data.get("tool_name"),
            "parameters": data.get("parameters") or data.get("input") or {},
        })
    return found


def rpc_error(body: dict | None) -> dict | None:
    """The `error` member of a JSON-RPC answer, or None."""
    error = (body or {}).get("error")
    return error if isinstance(error, dict) else None


def call_tool(session: boto3.Session, payload: dict, extra_headers: dict | None = None) -> dict:
    """Send a payload and return split_response. A network error becomes status None."""
    try:
        return split_response(post(session, payload, extra_headers))
    except httpx.HTTPError as exc:
        return {"status": None, "headers": {}, "body": None, "events": [],
                "text": f"{type(exc).__name__}: {exc}"}
