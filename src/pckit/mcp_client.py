"""A signed client for the Partner Central agent door (JSON-RPC over HTTPS)."""
from __future__ import annotations

import json
import random
import time
import uuid
from collections.abc import Callable
from typing import Any

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from . import aws, guard, ratelimit
from .agent_reply import AgentTurn, parse_turn
from .cassette import Cassette
from .config import Settings
from .errors import AuthFailed, InternalError, LimitExceeded, PcError, from_jsonrpc

MCP_URL = "https://partnercentral-agents-mcp.us-east-1.api.aws/mcp"
SERVICE = "partnercentral-agents-mcp"
REGION = "us-east-1"
PROTOCOL_VERSION = "2025-03-26"
LIMIT_WAITS = (1, 2, 4, 8, 16, 32)
INTERNAL_TRIES = 3


class McpClient:
    def __init__(self, settings: Settings, http: Any = None, cassette: Cassette | None = None,
                 session: boto3.Session | None = None, session_factory: Callable[[], boto3.Session] | None = None,
                 sleep: Callable[[float], None] = time.sleep, jitter: Callable[[], float] = random.random,
                 bucket: Any = None, other_bucket: Any = None):
        self.settings = settings
        self.http = http if http is not None else httpx.Client()
        self.cassette = cassette
        self._session = session
        self._factory = session_factory or (lambda: aws.session(settings))
        self._sleep, self._jitter = sleep, jitter
        self.bucket = bucket if bucket is not None else ratelimit.AGENT_MESSAGES
        self.other_bucket = other_bucket if other_bucket is not None else ratelimit.AGENT_OTHER
        self._id = 0
        self._mcp_session: str | None = None

    # ---- transport
    def _boto(self) -> boto3.Session:
        if self._session is None:
            self._session = self._factory()
        return self._session

    def _send(self, payload: dict, timeout: float = 180.0) -> httpx.Response:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self._mcp_session:
            headers["Mcp-Session-Id"] = self._mcp_session
        request = AWSRequest(method="POST", url=MCP_URL, data=body, headers=headers)
        SigV4Auth(self._boto().get_credentials().get_frozen_credentials(), SERVICE, REGION).add_auth(request)
        return self.http.post(MCP_URL, content=body, headers=dict(request.headers), timeout=timeout)

    @staticmethod
    def _operation(method: str, params: dict) -> str:
        return f"{method}:{params['name']}" if method == "tools/call" and "name" in params else method

    def _once(self, method: str, params: dict, on_event: Callable[[dict], None] | None) -> dict:
        self._id += 1
        response = self._send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        seen = response.headers.get("mcp-session-id")
        if seen:
            self._mcp_session = seen
        message: dict | None = None
        if "text/event-stream" in response.headers.get("content-type", ""):
            for line in response.text.splitlines():
                if not line.startswith("data:"):
                    continue
                try:
                    item = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if "result" in item or "error" in item:
                    message = item
                elif on_event:
                    on_event(item)
        else:
            try:
                message = response.json()
            except ValueError:
                message = None
        if message is None:
            raise PcError(response.status_code, response.text[:300])
        if "error" in message:
            raise from_jsonrpc(message["error"])
        return message.get("result", {})

    def _rpc(self, method: str, params: dict, on_event: Callable[[dict], None] | None = None) -> dict:
        operation = self._operation(method, params)
        request = {"method": method, "params": params}
        if self.cassette is not None and self.cassette.mode == "replay":
            return self.cassette.replay("mcp", SERVICE, operation, request)
        limit_waits, internal_tries, rebuilt = 0, 0, False
        while True:
            try:
                result = self._once(method, params, on_event)
                break
            except LimitExceeded:
                if limit_waits >= len(LIMIT_WAITS):
                    raise
                wait = LIMIT_WAITS[limit_waits]
                self._sleep(wait + wait * 0.5 * self._jitter())
                limit_waits += 1
            except InternalError:
                internal_tries += 1
                if internal_tries >= INTERNAL_TRIES:
                    raise
                self._sleep(internal_tries)
            except AuthFailed:
                if rebuilt:
                    raise
                rebuilt = True
                self._session = self._factory()
        if self.cassette is not None:
            self.cassette.record("mcp", SERVICE, operation, request, result)
        return result

    # ---- calls
    def initialize(self) -> dict:
        self.other_bucket.acquire()
        return self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": self.settings.source_product, "version": "0.2.1",
                           "integrator": self.settings.integrator, "sourceProduct": self.settings.source_product}})

    def list_tools(self) -> dict:
        self.other_bucket.acquire()
        return self._rpc("tools/list", {})

    def _meta(self) -> dict:
        return {"integrator": self.settings.integrator, "sourceProduct": self.settings.source_product}

    def send_message(self, content: list[dict], session_id: str | None = None, catalog: str | None = None,
                     on_event: Callable[[dict], None] | None = None) -> AgentTurn:
        catalog = catalog or self.settings.catalog
        guard.check(catalog, write=False)  # writes are guarded by the approval step and the Sandbox only key
        self.bucket.acquire()
        arguments: dict = {"content": content, "catalog": catalog}
        if session_id:
            arguments["sessionId"] = session_id
        meta = self._meta()
        if on_event:
            arguments["stream"] = True
            meta["progressToken"] = uuid.uuid4().hex
        result = self._rpc("tools/call", {"name": "sendMessage", "arguments": arguments, "_meta": meta}, on_event)
        return parse_turn(result)

    def get_session(self, session_id: str, catalog: str | None = None) -> dict:
        catalog = catalog or self.settings.catalog
        guard.check(catalog, write=False)
        self.other_bucket.acquire()
        return self._rpc("tools/call", {"name": "getSession", "arguments": {"sessionId": session_id, "catalog": catalog},
                                        "_meta": self._meta()})
