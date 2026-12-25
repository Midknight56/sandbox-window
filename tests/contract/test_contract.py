"""The same checks on the fake and, when asked, on the real Sandbox.

The live run needs the key file and PCKIT_CONTRACT_LIVE=yes. It uses at most 3 agent messages.
"""
import json
import os
import uuid
from pathlib import Path

import pytest

from pckit import aws, config, selling
from pckit.agent_reply import parse_turn
from pckit.fake import FakeAgent, FakePartnerCentral
from tests.samples import create_body, launched, new_attribution, row, start

LIVE = os.environ.get("PCKIT_CONTRACT_LIVE") == "yes" and bool(os.environ.get("PCKIT_KEY_FILE")) and Path(os.environ["PCKIT_KEY_FILE"]).exists()


@pytest.fixture(params=["fake", pytest.param("live", marks=pytest.mark.skipif(not LIVE, reason="set PCKIT_CONTRACT_LIVE=yes and have a key file"))])
def backend(request, now, tmp_path):
    if request.param == "fake":
        fake = FakePartnerCentral(clock=now)
        fake.add_solution("S-1000001")
        s = config.Settings(key_file=None, profile=None, data_dir=tmp_path, source_product="contract")
        return {"name": "fake", "settings": s, "fake": fake, "client": fake.client("partnercentral-selling"),
                "agent": FakeAgent([FakeAgent.approval_result("real", "t1"), FakeAgent.complete_result("cancelled")])}
    s = config.load_settings("contract")
    from pckit.mcp_client import McpClient
    return {"name": "live", "settings": s, "fake": None, "client": aws.client(s, "partnercentral-selling"),
            "agent": McpClient(s)}


def test_contract_create_get(backend):
    s, c = backend["settings"], backend["client"]
    body = create_body(f"Contract {uuid.uuid4().hex[:6]} (fictional)")
    made = selling.create_opportunity(s, body, client=c)
    got = selling.get_opportunity(s, made["Id"], client=c)
    assert got["Customer"]["Account"]["CompanyName"] == body["Customer"]["Account"]["CompanyName"]
    assert got["LifeCycle"]["Stage"] == "Prospect" and got["LifeCycle"]["ReviewStatus"] == "Pending Submission"
    assert got["Catalog"] == "Sandbox"


def test_contract_review_copy(backend):
    s, c = backend["settings"], backend["client"]
    made = selling.create_opportunity(s, create_body(f"Review {uuid.uuid4().hex[:6]} (fictional)"), client=c)
    selling.submit_co_sell(s, made["Id"], client=c)
    selling.play_aws_review(s, made["Id"], "Approved", client=c)
    assert selling.get_opportunity(s, made["Id"], client=c)["LifeCycle"]["ReviewStatus"] == "Approved"


def test_contract_cap(backend):
    if backend["name"] == "live":
        pytest.skip("needs a Launched opportunity, and the Sandbox has no valid solution (probe P4)")
    fake = backend["fake"]
    attribution = new_attribution(fake)
    a, b = launched(fake, "A (fictional)"), launched(fake, "B (fictional)")
    assert start(fake, attribution, [row(a, "40.00")])["Status"] == "COMPLETE"
    task = start(fake, attribution, [row(b, "70.00")])
    assert [e["ErrorCode"] for e in task["ErrorDetailList"]] == ["ALLOCATION_CAP_EXCEEDED"]


def test_contract_lock(backend):
    if backend["name"] == "live":
        pytest.skip("needs a Launched opportunity, and the Sandbox has no valid solution (probe P4)")
    fake = backend["fake"]
    attribution = new_attribution(fake)
    task = start(fake, attribution, [row(launched(fake), "10.00", 2026, 11)])
    assert [e["ErrorCode"] for e in task["ErrorDetailList"]] == ["IMMUTABLE_ALLOCATION"]


def test_contract_approval_shape(backend):
    agent = backend["agent"]
    if backend["name"] == "live":
        s, c = backend["settings"], backend["client"]
        oid = selling.create_opportunity(s, create_body(f"Agent {uuid.uuid4().hex[:6]} (fictional)"), client=c)["Id"]
        text = f"Please set the next steps of opportunity {oid} to exactly this sentence: Ring the buyer."
        turn = agent.send_message([{"type": "text", "text": text}])
        if turn.status != "requires_approval":
            # The agent does not always ask on the first message (seen 22 Dec 2026). Ask once more, same session.
            import time
            time.sleep(35)
            turn = agent.send_message([{"type": "text", "text": "Yes, please make that change now."}], session_id=turn.session_id)
    else:
        turn = agent.send_message([{"type": "text", "text": "set the next steps"}])
    assert turn.status == "requires_approval"
    assert turn.session_id and turn.approvals and turn.approvals[0].tool_use_id
    assert turn.approvals[0].tool_name
    if backend["name"] == "live":
        agent.send_message([{"type": "tool_approval_response", "toolUseId": turn.approvals[0].tool_use_id,
                             "decision": "reject", "message": "contract test"}], session_id=turn.session_id)
