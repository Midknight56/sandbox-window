"""Read what the Partner Central agent sends back.

Shape seen on 22 Dec 2026 (probes P3 and P5): `result.content` holds one text block whose text is JSON
with `role`, `status`, `sessionId` and `content` (blocks `serverToolUse`, `serverToolResult`,
`ASSISTANT_RESPONSE`, `tool_approval_request`). An approval request is `{"type":"tool_approval_request",
"content":{"text":"<JSON>"}}` and the JSON has `tool_use_id`, `tool_name`, `input`.
The guide's flat shape and a public rival's snake_case shape are accepted too.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .errors import ReplyShapeUnknown

GUIDE_SAMPLE_IDS = {"O1234567890", "O1234567891", "O9876543210", "O6789012345"}
_ID = re.compile(r"\bO[0-9]{1,19}\b")


@dataclass
class ApprovalRequest:
    tool_use_id: str | None
    tool_name: str | None
    parameters: dict


@dataclass
class AgentTurn:
    session_id: str | None
    status: str | None
    text: str
    approvals: list[ApprovalRequest] = field(default_factory=list)
    raw: Any = None


def _inner(result: dict) -> dict | None:
    for block in result.get("content") or []:
        if block.get("type") == "text":
            try:
                data = json.loads(block.get("text", ""))
            except ValueError:
                continue
            if isinstance(data, dict) and ("status" in data or "sessionId" in data or "content" in data):
                return data
    return None


def _approval(block: dict) -> ApprovalRequest:
    data = {**block, **(block.get("content") or {})}
    if isinstance(data.get("text"), str):
        try:
            data = {**data, **json.loads(data["text"])}
        except ValueError:
            pass
    return ApprovalRequest(
        tool_use_id=data.get("toolUseId") or data.get("tool_use_id"),
        tool_name=data.get("toolName") or data.get("tool_name"),
        parameters=data.get("parameters") or data.get("input") or {},
    )


def parse_turn(result: dict) -> AgentTurn:
    """Turn the `result` of a `sendMessage` call into an AgentTurn."""
    inner = _inner(result)
    source = inner if inner is not None else result
    meta = result.get("_meta") or {}
    session_id = source.get("sessionId") or result.get("sessionId") or meta.get("sessionId")
    status = source.get("status") or result.get("status") or meta.get("finalState")
    blocks = source.get("content") or []
    parts, approvals = [], []
    for block in blocks:
        kind = block.get("type")
        if kind == "text":
            parts.append(block.get("text", ""))
        elif kind == "ASSISTANT_RESPONSE":
            parts.append((block.get("content") or {}).get("text", ""))
        elif kind == "tool_approval_request":
            approvals.append(_approval(block))
    text = "\n".join(parts)
    if status == "requires_approval" and not approvals:
        raise ReplyShapeUnknown("The agent asked for approval but no approval block was found.", raw=text)
    return AgentTurn(session_id=session_id, status=status, text=text, approvals=approvals, raw=result)


def opportunity_ids(text: str) -> list[str]:
    """Opportunity ids in the text. Ids on a line that starts with "Opportunity ID" come first."""
    labelled: list[str] = []
    others: list[str] = []
    for line in text.splitlines():
        target = labelled if line.strip().lower().startswith("opportunity id") else others
        target.extend(_ID.findall(line))
    seen: list[str] = []
    for found in labelled + others:
        if found not in GUIDE_SAMPLE_IDS and found not in seen:
            seen.append(found)
    return seen
